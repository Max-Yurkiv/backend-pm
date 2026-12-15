import os
import httpx
from dotenv import load_dotenv

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")


def send_telegram_message(chat_id: str | None, text: str) -> bool:
    if not BOT_TOKEN or not chat_id:
        print(f"[Telegram Skip] chat_id={chat_id} | Повідомлення: {text}")
        return False

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML"
    }
    try:
        response = httpx.post(url, json=payload, timeout=5.0)
        response.raise_for_status()
        return True
    except Exception as e:
        print(f"[Telegram Error] Не вдалося надіслати повідомлення: {e}")
        return False