import hashlib
import logging
import re
import aiohttp
import feedparser
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

RSS_PATHS = [
    "/feed", "/rss", "/feed.xml", "/rss.xml", "/atom.xml",
    "/feeds/posts/default", "/feed/rss2", "/index.xml",
    "/news/rss", "/rss/news", "/?feed=rss2", "/feed/atom",
    "/export/rss2", "/rss2", "/articles/rss"
]

ARTICLE_SELECTORS = [
    "article a", "h1 a", "h2 a", "h3 a",
    ".news-item a", ".article a", ".post a",
    ".entry a", ".item a", ".headline a",
    "[class*='news'] a", "[class*='article'] a",
    "[class*='post'] a", "[class*='title'] a",
    "[class*='headline'] a", "[class*='story'] a",
]


class FeedParser:

    async def detect_feed(self, url: str) -> tuple:
        # 1. Прямая RSS ссылка
        if await self._try_parse_rss(url):
            return url, "RSS"

        # 2. Ищем RSS в HTML теге <link>
        feed_url = await self._find_rss_in_html(url)
        if feed_url:
            return feed_url, "RSS (автопоиск)"

        # 3. Перебираем популярные пути RSS
        base = url.rstrip("/")
        for path in RSS_PATHS:
            candidate = base + path
            if await self._try_parse_rss(candidate):
                return candidate, f"RSS ({path})"

        # 4. Если RSS нет — используем HTML парсинг
        if await self._try_fetch_html(url):
            return url, "HTML (прямой парсинг)"

        return None, ""

    async def _try_parse_rss(self, url: str) -> bool:
        try:
            async with aiohttp.ClientSession(headers=HEADERS) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=10), allow_redirects=True) as resp:
                    if resp.status != 200:
                        return False
                    text = await resp.text(errors="replace")
                    feed = feedparser.parse(text)
                    return len(feed.entries) > 0
        except Exception:
            return False

    async def _try_fetch_html(self, url: str) -> bool:
        try:
            async with aiohttp.ClientSession(headers=HEADERS) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=10), allow_redirects=True) as resp:
                    return resp.status == 200
        except Exception:
            return False

    async def _find_rss_in_html(self, url: str):
        try:
            async with aiohttp.ClientSession(headers=HEADERS) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=10), allow_redirects=True) as resp:
                    if resp.status != 200:
                        return None
                    html = await resp.text(errors="replace")
                    soup = BeautifulSoup(html, "html.parser")
                    for link in soup.find_all("link", rel=re.compile(r"alternate", re.I)):
                        t = link.get("type", "")
                        href = link.get("href", "").strip()
                        if ("rss" in t or "atom" in t) and href:
                            return href if href.startswith("http") else urljoin(url, href)
        except Exception as e:
            logger.error(f"_find_rss_in_html error: {e}")
        return None

    async def fetch_feed(self, url: str, source_type: str = "rss") -> list:
        if source_type == "html":
            return await self._fetch_html(url)
        else:
            items = await self._fetch_rss(url)
            if not items:
                items = await self._fetch_html(url)
            return items

    async def _fetch_rss(self, url: str) -> list:
        try:
            async with aiohttp.ClientSession(headers=HEADERS) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=15), allow_redirects=True) as resp:
                    if resp.status != 200:
                        return []
                    text = await resp.text(errors="replace")
            feed = feedparser.parse(text)
            return [self._parse_rss_entry(e) for e in feed.entries[:25]]
        except Exception as e:
            logger.error(f"_fetch_rss error ({url}): {e}")
            return []

    async def _fetch_html(self, url: str) -> list:
        try:
            async with aiohttp.ClientSession(headers=HEADERS) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=15), allow_redirects=True) as resp:
                    if resp.status != 200:
                        logger.warning(f"HTTP {resp.status} для {url}")
                        return []
                    html = await resp.text(errors="replace")

            soup = BeautifulSoup(html, "html.parser")
            parsed = urlparse(url)
            base_domain = f"{parsed.scheme}://{parsed.netloc}"
            base_netloc = parsed.netloc

            links = {}
            for selector in ARTICLE_SELECTORS:
                for a in soup.select(selector):
                    href = a.get("href", "").strip()
                    if not href or href == "#" or href.startswith("javascript"):
                        continue
                    if href.startswith("/"):
                        href = base_domain + href
                    elif not href.startswith("http"):
                        href = urljoin(url, href)
                    if base_netloc not in href:
                        continue
                    title = a.get_text(strip=True)
                    if len(title) > 15 and href not in links:
                        links[href] = title

            items = []
            for link, title in list(links.items())[:25]:
                item_id = hashlib.md5(link.encode()).hexdigest()
                items.append({
                    "id": item_id,
                    "title": title[:200],
                    "link": link,
                    "summary": "",
                    "image": None,
                })

            logger.info(f"HTML парсинг {url}: найдено {len(items)} статей")
            return items

        except Exception as e:
            logger.error(f"_fetch_html error ({url}): {e}")
            return []

    def _parse_rss_entry(self, entry) -> dict:
        item_id = (
            getattr(entry, "id", None) or
            getattr(entry, "link", None) or
            hashlib.md5(getattr(entry, "title", "").encode()).hexdigest()
        )
        title = BeautifulSoup(getattr(entry, "title", ""), "html.parser").get_text().strip()
        link = getattr(entry, "link", "")

        summary = ""
        if hasattr(entry, "summary"):
            summary = BeautifulSoup(entry.summary, "html.parser").get_text().strip()
        summary = re.sub(r'\s+', ' ', summary).strip()

        image = None
        if hasattr(entry, "media_thumbnail") and entry.media_thumbnail:
            image = entry.media_thumbnail[0].get("url")
        elif hasattr(entry, "media_content") and entry.media_content:
            image = entry.media_content[0].get("url")
        elif hasattr(entry, "enclosures") and entry.enclosures:
            for enc in entry.enclosures:
                if enc.get("type", "").startswith("image"):
                    image = enc.get("href")
                    break
        if not image and hasattr(entry, "content"):
            for c in entry.content:
                img = BeautifulSoup(c.get("value", ""), "html.parser").find("img")
                if img and img.get("src"):
                    image = img["src"]
                    break

        return {
            "id": item_id,
            "title": title[:200],
            "link": link,
            "summary": summary[:800],
            "image": image,
        }

    async def fetch_and_save_seen(self, url: str, source_id: int, db, source_type: str = "rss"):
        items = await self.fetch_feed(url, source_type)
        for item in items:
            db.mark_seen(source_id, item["id"])
        logger.info(f"Отмечено {len(items)} существующих элементов для source_id={source_id}")

    async def check_source(self, source: dict, db) -> list:
        source_id = source["id"]
        url = source["url"]
        source_type = "html" if source.get("type") == "html" else "rss"

        items = await self.fetch_feed(url, source_type)
        db.update_last_check(source_id)

        new_items = []
        for item in reversed(items):
            if not db.is_seen(source_id, item["id"]):
                db.mark_seen(source_id, item["id"])
                new_items.append(item)

        if new_items:
            logger.info(f"Новых: {len(new_items)} для {url}")

        return new_items
