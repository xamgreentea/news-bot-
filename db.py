import sqlite3
import logging
from datetime import datetime

logger = logging.getLogger(__name__)

DB_PATH = "news_bot.db"


class Database:
    def __init__(self):
        self.path = DB_PATH

    def init(self):
        with sqlite3.connect(self.path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    url TEXT NOT NULL,
                    type TEXT NOT NULL DEFAULT 'rss',
                    name TEXT,
                    last_check TEXT,
                    active INTEGER DEFAULT 1,
                    UNIQUE(chat_id, url)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS seen_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_id INTEGER NOT NULL,
                    item_id TEXT NOT NULL,
                    seen_at TEXT NOT NULL,
                    UNIQUE(source_id, item_id)
                )
            """)
            conn.commit()
        logger.info("База данных инициализирована")

    def add_source(self, chat_id: int, url: str, type_: str, name: str = None):
        try:
            with sqlite3.connect(self.path) as conn:
                cursor = conn.execute(
                    "INSERT INTO sources (chat_id, url, type, name) VALUES (?, ?, ?, ?)",
                    (chat_id, url, type_, name)
                )
                conn.commit()
                return cursor.lastrowid
        except sqlite3.IntegrityError:
            return None  # Уже существует

    def get_sources(self, chat_id: int) -> list:
        with sqlite3.connect(self.path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM sources WHERE chat_id = ? AND active = 1 ORDER BY id",
                (chat_id,)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_all_sources(self) -> list:
        with sqlite3.connect(self.path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM sources WHERE active = 1"
            ).fetchall()
            return [dict(r) for r in rows]

    def remove_source(self, chat_id: int, source_id: int) -> bool:
        with sqlite3.connect(self.path) as conn:
            cursor = conn.execute(
                "UPDATE sources SET active = 0 WHERE id = ? AND chat_id = ?",
                (source_id, chat_id)
            )
            conn.commit()
            return cursor.rowcount > 0

    def update_last_check(self, source_id: int):
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "UPDATE sources SET last_check = ? WHERE id = ?",
                (datetime.now().isoformat(), source_id)
            )
            conn.commit()

    def is_seen(self, source_id: int, item_id: str) -> bool:
        with sqlite3.connect(self.path) as conn:
            row = conn.execute(
                "SELECT 1 FROM seen_items WHERE source_id = ? AND item_id = ?",
                (source_id, item_id)
            ).fetchone()
            return row is not None

    def mark_seen(self, source_id: int, item_id: str):
        try:
            with sqlite3.connect(self.path) as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO seen_items (source_id, item_id, seen_at) VALUES (?, ?, ?)",
                    (source_id, item_id, datetime.now().isoformat())
                )
                conn.commit()
        except Exception as e:
            logger.error(f"mark_seen error: {e}")

    def cleanup_old_seen(self, days: int = 30):
        """Чистим старые записи чтобы не раздувать БД."""
        with sqlite3.connect(self.path) as conn:
            conn.execute(
                "DELETE FROM seen_items WHERE seen_at < datetime('now', ?)",
                (f"-{days} days",)
            )
            conn.commit()
