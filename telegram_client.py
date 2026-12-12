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


class DeliveryRejected(Exception):
    """Telegram explicitly rejected the send, so a later attempt is safe."""


class DeliveryUncertain(Exception):
    """The request may have reached Telegram. Repeating it could deliver twice."""


def send_scheduled_message(text, check_window, *, buttons=None, preview_url=None, parse_mode=None):
    token = os.environ.get("TELEGRAM_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        raise DeliveryRejected("Missing Telegram configuration")
    payload = {"chat_id": chat_id, "text": text}
    if parse_mode:
        payload["parse_mode"] = parse_mode
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": buttons}
    if preview_url:
        payload["link_preview_options"] = {
            "url": preview_url,
            "prefer_small_media": True,
            "show_above_text": True,
        }
    url = f"https://api.telegram.org/bot{token}/sendMessage"

    def post():
        check_window()
        try:
            response = requests.post(url, json=payload, timeout=15, allow_redirects=False)
            return response.status_code, response.json()
        except requests.ConnectTimeout:
            raise DeliveryRejected("Telegram connection timed out") from None
        except (ValueError, requests.RequestException):
            raise DeliveryUncertain("Telegram delivery could not be confirmed") from None

    status, data = post()
    if preview_url and status == 400 and isinstance(data, dict) and data.get("ok") is False:
        del payload["link_preview_options"]
        status, data = post()
    if isinstance(data, dict):
        if status == 200 and data.get("ok") is True:
            return
        if 400 <= status < 500 and data.get("ok") is False:
            raise DeliveryRejected(f"Telegram explicitly rejected the message (HTTP {status})")
    raise DeliveryUncertain(f"Telegram delivery could not be confirmed (HTTP {status})")
