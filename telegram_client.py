import os

import requests


def send_to_telegram(text: str, buttons=None):
    token = os.getenv("TELEGRAM_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("ERROR: Нет токена или ID чата")
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "MarkdownV2"}

    if buttons:
        payload["reply_markup"] = {"inline_keyboard": buttons}

    try:
        response = requests.post(url, json=payload, timeout=15)
        if response.status_code == 200 and response.json().get("ok"):
            print("✅ Сообщение отправлено!")
            return True
        print(f"❌ Ошибка Telegram: {response.text[:500]}")
        return False
    except Exception as e:
        print("❌ Исключение при отправке Telegram")
        return False


def send_plant_to_telegram(text: str, buttons, plant_id: str):
    """Send a 64px JPEG as a document tile, avoiding full-width photo bubbles."""
    import json
    from pathlib import Path
    token = os.getenv("TELEGRAM_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("ERROR: Нет токена или ID чата")
        return False
    image = Path(__file__).resolve().parent / "assets" / "thumbs" / (plant_id + ".jpg")
    try:
        with image.open("rb") as document, image.open("rb") as thumbnail:
            response = requests.post(
                f"https://api.telegram.org/bot{token}/sendDocument",
                data={"chat_id": chat_id, "caption": text, "parse_mode": "MarkdownV2",
                      "disable_content_type_detection": "true",
                      "reply_markup": json.dumps({"inline_keyboard": buttons}, ensure_ascii=False)},
                files={"document": (plant_id + ".jpg", document, "image/jpeg"),
                       "thumbnail": ("thumb.jpg", thumbnail, "image/jpeg")},
                timeout=20,
            )
        if response.ok and response.json().get("ok"):
            return response.json()["result"]
        print(f"Telegram sendDocument: HTTP {response.status_code}")
        if response.status_code == 400:
            # A rejected request did not create a message; retain reminders even
            # if Telegram rejects a thumbnail or document on a given client/API.
            return send_to_telegram(text, buttons)
        return False
    except (OSError, ValueError, requests.RequestException):
        print("Telegram document delivery failed")
        return False
