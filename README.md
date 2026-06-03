# 📰 News Aggregator Bot

Telegram-бот для мониторинга новостей с сайтов и Instagram.

## Быстрый старт

### 1. Получи токен бота
1. Напиши [@BotFather](https://t.me/BotFather) в Telegram
2. Отправь `/newbot`
3. Следуй инструкциям, получи токен вида `1234567890:ABC...`

### 2. Настрой переменные окружения
```bash
cp .env.example .env
# Открой .env и вставь свой токен
```

### 3. Установи зависимости (локально)
```bash
pip install -r requirements.txt
python bot.py
```

---

## 🚀 Деплой на Railway (рекомендуется, бесплатно)

1. Зарегистрируйся на [railway.app](https://railway.app)
2. Нажми **New Project → Deploy from GitHub repo**
3. Загрузи файлы бота в GitHub репозиторий
4. В Railway: **Variables → Add Variable**:
   - `BOT_TOKEN` = твой токен от BotFather
   - `CHECK_INTERVAL` = `300` (5 минут)
5. Деплой произойдёт автоматически

### Альтернативы:
- **Render.com** — бесплатный план, деплой через GitHub
- **VPS** (DigitalOcean, Hetzner) — полный контроль, ~$5/мес

---

## 📱 Команды бота

| Команда | Описание |
|---------|----------|
| `/start` | Начало работы |
| `/add_site https://lenta.ru` | Добавить сайт |
| `/add_instagram username` | Добавить Instagram |
| `/list` | Список источников |
| `/remove 3` | Удалить источник по ID |
| `/check` | Проверить сейчас |
| `/status` | Статус бота |

---

## 📸 Instagram

Бот использует **RSSHub** (rsshub.app) для получения постов Instagram через RSS.

**Альтернативные RSS-прокси для Instagram:**
- `https://rsshub.app/picuki/profile/USERNAME`
- `https://rss.app/feeds/...` (платный сервис rss.app)

> ⚠️ Instagram активно борется с парсерами. Если посты не приходят,
> возможно публичный RSSHub заблокирован. В этом случае используй
> [самохостинг RSSHub](https://docs.rsshub.app/guide/install).

---

## 📁 Структура файлов

```
news_bot/
├── bot.py          # Основной файл бота
├── db.py           # База данных SQLite
├── parser.py       # Парсер RSS и HTML
├── requirements.txt
├── Dockerfile
├── .env.example
└── README.md
```
