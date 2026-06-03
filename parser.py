import hashlib
import logging
import re
import aiohttp
import feedparser
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; NewsBot/1.0; +https://t.me/your_bot)"
}

# Популярные RSS-пути для автопоиска
RSS_PATHS = [
    "/feed", "/rss", "/feed.xml", "/rss.xml", "/atom.xml",
    "/feeds/posts/default", "/feed/rss2", "/index.xml",
    "/news/rss", "/rss/news", "/?feed=rss2", "/feed/atom"
]


class FeedParser:

    async def detect_feed(self, url: str) -> tuple[str | None, str]:
        """Определяет RSS-ленту для сайта. Возвращает (feed_url, type)."""
        # 1. Проверяем — может уже прямая ссылка на RSS
        direct = await self._try_parse_rss(url)
        if direct:
            return url, "RSS (прямая ссылка)"

        # 2. Ищем <link rel="alternate"> в HTML
        feed_url = await self._find_rss_in_html(url)
        if feed_url:
            return feed_url, "RSS (из HTML)"

        # 3. Перебираем популярные пути
        base = url.rstrip("/")
        for path in RSS_PATHS:
            candidate = base + path
            if await self._try_parse_rss(candidate):
                return candidate, f"RSS ({path})"

        return None, ""

    async def _try_parse_rss(self, url: str) -> bool:
        try:
            async with aiohttp.ClientSession(headers=HEADERS) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    if resp.status != 200:
                        return False
                    text = await resp.text(errors="replace")
                    feed = feedparser.parse(text)
                    return bool(feed.entries)
        except Exception:
            return False

    async def _find_rss_in_html(self, url: str) -> str | None:
        try:
            async with aiohttp.ClientSession(headers=HEADERS) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    if resp.status != 200:
                        return None
                    html = await resp.text(errors="replace")
                    soup = BeautifulSoup(html, "html.parser")

                    for link in soup.find_all("link", rel=re.compile(r"alternate", re.I)):
                        t = link.get("type", "")
                        href = link.get("href", "")
                        if ("rss" in t or "atom" in t) and href:
                            if href.startswith("http"):
                                return href
                            else:
                                from urllib.parse import urljoin
                                return urljoin(url, href)
        except Exception as e:
            logger.error(f"_find_rss_in_html error: {e}")
        return None

    async def fetch_feed(self, url: str) -> list[dict]:
        """Загружает и парсит RSS/Atom ленту."""
        try:
            async with aiohttp.ClientSession(headers=HEADERS) as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    if resp.status != 200:
                        logger.warning(f"HTTP {resp.status} для {url}")
                        return []
                    text = await resp.text(errors="replace")

            feed = feedparser.parse(text)
            items = []

            for entry in feed.entries[:20]:  # Максимум 20 последних
                item = self._parse_entry(entry)
                items.append(item)

            return items

        except Exception as e:
            logger.error(f"fetch_feed error ({url}): {e}")
            return []

    def _parse_entry(self, entry) -> dict:
        # ID
        item_id = (
            getattr(entry, "id", None) or
            getattr(entry, "link", None) or
            hashlib.md5(getattr(entry, "title", "").encode()).hexdigest()
        )

        # Заголовок
        title = getattr(entry, "title", "").strip()
        title = BeautifulSoup(title, "html.parser").get_text()

        # Ссылка
        link = getattr(entry, "link", "")

        # Краткое описание
        summary = ""
        if hasattr(entry, "summary"):
            summary = BeautifulSoup(entry.summary, "html.parser").get_text().strip()
        elif hasattr(entry, "description"):
            summary = BeautifulSoup(entry.description, "html.parser").get_text().strip()

        # Чистим лишние пробелы
        summary = re.sub(r'\s+', ' ', summary).strip()

        # Картинка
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

        # Ищем картинку в content
        if not image and hasattr(entry, "content"):
            for c in entry.content:
                soup = BeautifulSoup(c.get("value", ""), "html.parser")
                img = soup.find("img")
                if img and img.get("src"):
                    image = img["src"]
                    break

        return {
            "id": item_id,
            "title": title[:200] if title else "",
            "link": link,
            "summary": summary[:800] if summary else "",
            "image": image,
        }

    async def fetch_and_save_seen(self, url: str, source_id: int, db):
        """Загружает текущие элементы и помечает как уже виденные (чтобы не спамить при добавлении)."""
        items = await self.fetch_feed(url)
        for item in items:
            db.mark_seen(source_id, item["id"])
        logger.info(f"Отмечено {len(items)} существующих элементов для source_id={source_id}")

    async def check_source(self, source: dict, db) -> list[dict]:
        """Проверяет источник и возвращает НОВЫЕ элементы."""
        source_id = source["id"]
        url = source["url"]

        items = await self.fetch_feed(url)
        db.update_last_check(source_id)

        new_items = []
        for item in reversed(items):  # Старые сначала
            if not db.is_seen(source_id, item["id"]):
                db.mark_seen(source_id, item["id"])
                new_items.append(item)

        if new_items:
            logger.info(f"Новых элементов: {len(new_items)} для {url}")

        return new_items
