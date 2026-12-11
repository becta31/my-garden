import os
from urllib.parse import urlencode

import requests

CARD_ENDPOINT = "https://my-garden-bot.becta31.workers.dev/card"


def send_to_telegram(text: str, buttons=None, parse_mode="MarkdownV2"):
    token = os.getenv("TELEGRAM_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("ERROR: Нет токена или ID чата")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text}
    if parse_mode:
        payload["parse_mode"] = parse_mode

    if buttons:
        payload["reply_markup"] = {"inline_keyboard": buttons}

    try:
        response = requests.post(url, json=payload, timeout=15)
        if response.status_code == 200 and response.json().get("ok"):
            print("✅ Сообщение отправлено!")
            return True
        print(f"❌ Ошибка Telegram: {response.text[:500]}")
        return False
    except Exception:
        print("❌ Исключение при отправке Telegram")
        return False


def send_plant_to_telegram(text: str, buttons, plant_id: str, preview_url: str = None):
    """Send a compact plant card via Telegram link preview with small media on the right."""
    token = os.getenv("TELEGRAM_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("ERROR: Нет токена или ID чата")
        return False

    url = preview_url or f"{CARD_ENDPOINT}?{urlencode({'p': plant_id})}"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "link_preview_options": {
            "url": url,
            "prefer_small_media": True,
            "show_above_text": True,
        },
        "reply_markup": {"inline_keyboard": buttons},
    }
    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json=payload,
            timeout=20,
        )
        if response.ok and response.json().get("ok"):
            return response.json()["result"]
        print(f"Telegram sendMessage preview: HTTP {response.status_code}")
        if response.status_code == 400:
            # Retain reminders even if Telegram rejects a link preview on a given client/API.
            return send_to_telegram(text, buttons, parse_mode=None)
        return False
    except (OSError, ValueError, requests.RequestException):
        print("Telegram card delivery failed")
        return False
