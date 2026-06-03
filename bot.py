import asyncio
import logging
import os
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import Message
from db import Database
from parser import FeedParser

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "300"))  # секунды, по умолчанию 5 минут

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
db = Database()
parser = FeedParser()


@dp.message(Command("start"))
async def cmd_start(message: Message):
    await message.answer(
        "👋 <b>Привет! Я бот-агрегатор новостей.</b>\n\n"
        "Я слежу за сайтами и Instagram-аккаунтами и сразу присылаю тебе новые публикации.\n\n"
        "<b>Команды:</b>\n"
        "/add_site <code>https://example.com</code> — добавить сайт (RSS или HTML)\n"
        "/add_instagram <code>username</code> — добавить Instagram аккаунт\n"
        "/list — список отслеживаемых источников\n"
        "/remove <code>ID</code> — удалить источник по ID\n"
        "/check — проверить новости прямо сейчас\n"
        "/status — статус бота\n"
        "/help — помощь",
        parse_mode="HTML"
    )


@dp.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "<b>📚 Помощь</b>\n\n"
        "<b>Добавить сайт:</b>\n"
        "<code>/add_site https://lenta.ru</code>\n"
        "<code>/add_site https://tass.ru/rss/v2.xml</code>\n\n"
        "<b>Добавить Instagram:</b>\n"
        "<code>/add_instagram kremlin_russia_en</code>\n"
        "(используется публичный RSS через nitter/rsshub)\n\n"
        "<b>Управление:</b>\n"
        "/list — все источники\n"
        "/remove 3 — удалить источник с ID=3\n"
        "/check — проверить сейчас\n\n"
        "<b>Интервал проверки:</b> каждые 5 минут",
        parse_mode="HTML"
    )


@dp.message(Command("add_site"))
async def cmd_add_site(message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("❌ Укажи URL сайта.\nПример: <code>/add_site https://lenta.ru</code>", parse_mode="HTML")
        return

    url = parts[1].strip()
    if not url.startswith("http"):
        url = "https://" + url

    chat_id = message.chat.id
    msg = await message.answer("🔍 Проверяю сайт...")

    feed_url, feed_type = await parser.detect_feed(url)

    if not feed_url:
        await msg.edit_text(
            f"❌ Не удалось найти RSS-ленту для <code>{url}</code>\n\n"
            "Попробуй добавить прямую ссылку на RSS, например:\n"
            f"<code>/add_site {url}/feed</code>\n"
            f"<code>/add_site {url}/rss</code>",
            parse_mode="HTML"
        )
        return

    db_type = "html" if "HTML" in feed_type else "rss"
    source_id = db.add_source(chat_id, feed_url, db_type, url)
    if source_id is None:
        await msg.edit_text(f"⚠️ Этот сайт уже добавлен!", parse_mode="HTML")
        return

    # Сохраняем текущие публикации чтобы не спамить при первом запуске
    await parser.fetch_and_save_seen(feed_url, source_id, db, db_type)

    await msg.edit_text(
        f"✅ <b>Сайт добавлен!</b>\n"
        f"🔗 {feed_url}\n"
        f"📋 Тип: {feed_type}\n"
        f"🆔 ID источника: <code>{source_id}</code>\n\n"
        "Буду присылать новые публикации!",
        parse_mode="HTML"
    )


@dp.message(Command("add_instagram"))
async def cmd_add_instagram(message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.answer(
            "❌ Укажи Instagram username.\n"
            "Пример: <code>/add_instagram bbcrussian</code>",
            parse_mode="HTML"
        )
        return

    username = parts[1].strip().lstrip("@")
    chat_id = message.chat.id

    msg = await message.answer(f"🔍 Подключаю Instagram @{username}...")

    # Используем RSSHub публичный инстанс для Instagram
    feed_url = f"https://rsshub.app/picuki/profile/{username}"

    source_id = db.add_source(chat_id, feed_url, "instagram", f"instagram:{username}")
    if source_id is None:
        await msg.edit_text(f"⚠️ @{username} уже отслеживается!", parse_mode="HTML")
        return

    await parser.fetch_and_save_seen(feed_url, source_id, db, db_type)

    await msg.edit_text(
        f"✅ <b>Instagram добавлен!</b>\n"
        f"👤 @{username}\n"
        f"🆔 ID источника: <code>{source_id}</code>\n\n"
        "⚠️ <i>Примечание: Instagram часто блокирует парсеры. "
        "Если посты не приходят — попробуй команду /check</i>",
        parse_mode="HTML"
    )


@dp.message(Command("list"))
async def cmd_list(message: Message):
    chat_id = message.chat.id
    sources = db.get_sources(chat_id)

    if not sources:
        await message.answer("📭 Нет добавленных источников.\nДобавь через /add_site или /add_instagram")
        return

    text = "📋 <b>Твои источники:</b>\n\n"
    for s in sources:
        icon = "📸" if s["type"] == "instagram" else "🌐"
        name = s["name"] or s["url"]
        text += f"{icon} <b>ID {s['id']}</b>: {name}\n"
        if s["last_check"]:
            text += f"   └ Последняя проверка: {s['last_check'][:16]}\n"
        text += "\n"

    text += "Удалить: <code>/remove ID</code>"
    await message.answer(text, parse_mode="HTML")


@dp.message(Command("remove"))
async def cmd_remove(message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("❌ Укажи ID источника.\nПример: <code>/remove 3</code>", parse_mode="HTML")
        return

    try:
        source_id = int(parts[1].strip())
    except ValueError:
        await message.answer("❌ ID должен быть числом.", parse_mode="HTML")
        return

    chat_id = message.chat.id
    success = db.remove_source(chat_id, source_id)

    if success:
        await message.answer(f"✅ Источник <b>ID {source_id}</b> удалён.", parse_mode="HTML")
    else:
        await message.answer(f"❌ Источник с ID {source_id} не найден.", parse_mode="HTML")


@dp.message(Command("check"))
async def cmd_check(message: Message):
    chat_id = message.chat.id
    sources = db.get_sources(chat_id)

    if not sources:
        await message.answer("📭 Нет источников для проверки.")
        return

    msg = await message.answer(f"🔄 Проверяю {len(sources)} источников...")
    total_new = 0

    for source in sources:
        new_items = await parser.check_source(source, db)
        for item in new_items:
            await send_news_item(bot, chat_id, item, source)
            total_new += 1
            await asyncio.sleep(0.5)

    if total_new == 0:
        await msg.edit_text("✅ Проверено. Новых публикаций нет.")
    else:
        await msg.edit_text(f"✅ Готово! Отправлено <b>{total_new}</b> новых публикаций.", parse_mode="HTML")


@dp.message(Command("status"))
async def cmd_status(message: Message):
    chat_id = message.chat.id
    sources = db.get_sources(chat_id)
    await message.answer(
        f"🤖 <b>Статус бота</b>\n\n"
        f"📊 Источников: <b>{len(sources)}</b>\n"
        f"⏱ Интервал проверки: <b>{CHECK_INTERVAL // 60} мин</b>\n"
        f"✅ Бот работает",
        parse_mode="HTML"
    )


async def send_news_item(bot: Bot, chat_id: int, item: dict, source: dict):
    icon = "📸" if source["type"] == "instagram" else "📰"
    source_name = source["name"] or source["url"]

    text = f"{icon} <b>{source_name}</b>\n\n"

    if item.get("title"):
        text += f"<b>{item['title']}</b>\n\n"

    if item.get("summary"):
        summary = item["summary"][:600]
        if len(item["summary"]) > 600:
            summary += "..."
        text += f"{summary}\n\n"

    if item.get("link"):
        text += f"🔗 <a href='{item['link']}'>Читать полностью</a>"

    try:
        if item.get("image"):
            await bot.send_photo(
                chat_id,
                item["image"],
                caption=text[:1024],
                parse_mode="HTML"
            )
        else:
            await bot.send_message(chat_id, text[:4096], parse_mode="HTML", disable_web_page_preview=False)
    except Exception as e:
        logger.error(f"Ошибка отправки: {e}")
        try:
            await bot.send_message(chat_id, text[:4096], parse_mode="HTML")
        except Exception as e2:
            logger.error(f"Повторная ошибка: {e2}")


async def background_checker():
    """Фоновая задача — периодически проверяет все источники."""
    await asyncio.sleep(30)  # Ждём старт бота
    while True:
        try:
            all_sources = db.get_all_sources()
            logger.info(f"Фоновая проверка: {len(all_sources)} источников")

            for source in all_sources:
                new_items = await parser.check_source(source, db)
                for item in new_items:
                    await send_news_item(bot, source["chat_id"], item, source)
                    await asyncio.sleep(0.5)

        except Exception as e:
            logger.error(f"Ошибка фоновой проверки: {e}")

        await asyncio.sleep(CHECK_INTERVAL)


async def main():
    db.init()
    logger.info("Бот запущен!")
    asyncio.create_task(background_checker())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
