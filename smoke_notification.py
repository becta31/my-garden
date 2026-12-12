"""Live delivery + Worker edit on reserved test ID. Never creates garden events."""
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import requests
from interactive import make_buttons
from notification_format import water_card_description, card_preview_url, season_title, blocked_feed_description
from send_tasks import load_plants
from telegram_client import send_plant_to_telegram

HOST = "https://my-garden-bot.becta31.workers.dev"
EVENTS = "https://api.github.com/repos/becta31/my-garden/contents/garden_events.json"
TEST_ID = "0" * 24


def state_sha():
    r = requests.get(
        EVENTS,
        params={"ref": "main"},
        headers={"Authorization": "Bearer " + os.environ["GARDEN_GITHUB_TOKEN"]},
        timeout=20,
    )
    if not r.ok:
        raise RuntimeError("Smoke history read failed")
    return r.json()["sha"]


def build_smoke_card(plant, month, label="🧪 ТЕСТ · оформление, без записи ухода", cache_key=None):
    feed_info = (
        blocked_feed_description(plant["feedBlockedUntil"])
        if plant.get("feedBlockedUntil")
        else "🧪 Подкормка: не назначена"
    )
    desc = water_card_description(plant, feed_info)
    url = card_preview_url(plant["id"], season_title(month), desc, cache_key=cache_key)
    return label, url


def run_smoke(secret, all_plants=False):
    before = state_sha()
    plants = load_plants()
    month = datetime.now(timezone.utc).astimezone(ZoneInfo("Europe/Moscow")).month
    violet = next(p for p in plants if p["id"] == "violets")
    buttons = make_buttons(["w", "m", "s"], TEST_ID)

    text, preview_url = build_smoke_card(violet, month, cache_key="smoke")
    msg = send_plant_to_telegram(text, buttons, violet["id"], preview_url=preview_url)
    if not isinstance(msg, dict) or not msg.get("link_preview_options"):
        raise RuntimeError("Smoke: Telegram did not return link_preview_options")
    if msg.get("reply_markup", {}).get("inline_keyboard") != buttons:
        raise RuntimeError("Smoke: Telegram keyboard differs from requested layout")

    chat_id = str(os.environ["TELEGRAM_CHAT_ID"])
    print("Smoke: send response chat matches configured ID =", str(msg.get("chat", {}).get("id")) == chat_id, flush=True)

    message = {
        "chat": {"id": chat_id},
        "message_id": msg["message_id"],
        "text": msg["text"],
        "entities": msg.get("entities", []),
        "link_preview_options": msg.get("link_preview_options"),
    }
    headers = {"X-Telegram-Bot-Api-Secret-Token": secret}
    probe = requests.post(HOST + "/telegram", headers=headers, json={}, timeout=20)
    if probe.status_code != 200:
        raise RuntimeError(f"Smoke: signed probe rejected HTTP {probe.status_code}")

    r = requests.post(
        HOST + "/telegram",
        headers=headers,
        json={
            "callback_query": {
                "id": "synthetic-garden-smoke",
                "data": "s:" + TEST_ID,
                "from": {"id": chat_id},
                "message": message,
            }
        },
        timeout=30,
    )
    if r.status_code != 200 or r.text != "Test OK":
        raise RuntimeError(f"Smoke: Worker edit failed HTTP {r.status_code}")
    if state_sha() != before:
        raise RuntimeError("Smoke: garden history changed during test")
    print("Live Telegram link-preview edit: succeeded; garden history SHA unchanged", flush=True)

    targets = plants if all_plants else [violet]
    for plant in targets:
        label = f"🧪 ТЕСТ · {plant['name']} · без записи ухода"
        p_text, p_url = build_smoke_card(plant, month, label=label, cache_key="smoke-preview")
        preview = send_plant_to_telegram(p_text, buttons, plant["id"], preview_url=p_url)
        if not isinstance(preview, dict) or not preview.get("link_preview_options"):
            raise RuntimeError(f"Smoke: preview delivery failed for {plant['id']}")
    print(f"Interactive preview delivered ({len(targets)} plant(s), test only)", flush=True)


def run_delivery_smoke():
    before = state_sha()
    plant = next(p for p in load_plants() if p["id"] == "violets")
    month = datetime.now(timezone.utc).astimezone(ZoneInfo("Europe/Moscow")).month
    buttons = make_buttons(["w", "m", "s"], TEST_ID)
    text, url = build_smoke_card(plant, month, label="🧪 ТЕСТ · новый планировщик · без записи ухода")
    msg = send_plant_to_telegram(text, buttons, plant["id"], preview_url=url)
    if not isinstance(msg, dict) or not msg.get("link_preview_options"):
        raise RuntimeError("Test delivery failed")
    if msg.get("reply_markup", {}).get("inline_keyboard") != buttons:
        raise RuntimeError("Test keyboard verification failed")
    if str(msg.get("chat", {}).get("id")) != os.environ["TELEGRAM_CHAT_ID"]:
        raise RuntimeError("Test chat verification failed")
    if state_sha() != before:
        raise RuntimeError("Garden event file changed during test")
    print("Telegram accepted the marked test card. Garden event file SHA unchanged.")


if __name__ == "__main__":
    try:
        run_delivery_smoke()
    except Exception as exc:
        # HTTP exceptions may include the bot token in the URL.
        raise SystemExit(str(exc) if type(exc) is RuntimeError else type(exc).__name__)
