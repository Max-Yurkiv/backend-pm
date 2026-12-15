import os
import telebot
from dotenv import load_dotenv
from database import SessionLocal
from models import User, UserRole

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

if not BOT_TOKEN:
    raise ValueError("Не знайдено BOT_TOKEN у файлі .env")

bot = telebot.TeleBot(BOT_TOKEN)

ROLE_MAP = {
    "boss": UserRole.BOSS,
    "accountant": UserRole.ACCOUNTANT,
    "designer": UserRole.DESIGNER,
    "programmer": UserRole.PROGRAMMER,
}


@bot.message_handler(commands=["start", "help"])
def send_welcome(message):
    text = (
        "👋 Вітаю в системі сповіщень IT-компанії!\n\n"
        "Щоб отримувати завдання, прив'яжіть свою роль командою:\n"
        "<code>/bind boss</code> — Бос\n"
        "<code>/bind accountant</code> — Бухгалтер\n"
        "<code>/bind designer</code> — Дизайнер\n"
        "<code>/bind programmer</code> — Програміст"
    )
    bot.reply_to(message, text, parse_mode="HTML")


@bot.message_handler(commands=["bind"])
def bind_role(message):
    parts = message.text.strip().split()
    if len(parts) != 2 or parts[1].lower() not in ROLE_MAP:
        bot.reply_to(message, "❌ Вкажіть коректну роль. Приклад: /bind accountant")
        return

    role = ROLE_MAP[parts[1].lower()]
    chat_id = str(message.chat.id)

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.role == role).first()
        if not user:
            bot.reply_to(message, "⚠️ Спочатку запустіть бекенд (main.py), щоб створилися ролі в БД.")
            return

        user.telegram_chat_id = chat_id
        db.commit()
        bot.reply_to(
            message,
            f"✅ Успішно! Ваш Telegram (ID: {chat_id}) прив'язано до ролі <b>{role.value.upper()}</b>.",
            parse_mode="HTML"
        )
    finally:
        db.close()


if __name__ == "__main__":
    print("🤖 Telegram-бот запущений і чекає на команди...")
    bot.infinity_polling()