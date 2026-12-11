"""Live delivery + Worker edit on reserved test ID. Never creates garden events."""
import os
from datetime import datetime, timezone
import requests
from interactive import make_buttons
from notification_format import plant_card
from send_tasks import load_plants, md_escape
from telegram_client import send_plant_to_telegram

HOST="https://my-garden-bot.becta31.workers.dev"
EVENTS="https://api.github.com/repos/becta31/my-garden/contents/garden_events.json"
TEST_ID="0"*24

def state_sha():
    r=requests.get(EVENTS,params={"ref":"main"},headers={"Authorization":"Bearer "+os.environ["GARDEN_GITHUB_TOKEN"]},timeout=20)
    if not r.ok:
        raise RuntimeError("Smoke history read failed")
    return r.json()["sha"]

def run_smoke(secret):
    before=state_sha()
    plant=next(p for p in load_plants() if p["id"]=="violets")
    text=md_escape("🧪 ТЕСТ — оформление, не полив")+"\n"+plant_card(plant,"💧 "+plant["waterCheck"],"🧪 Подкормка: не назначена")
    buttons=make_buttons(["w","m","s"],TEST_ID)
    msg=send_plant_to_telegram(text,buttons,plant["id"])
    if not isinstance(msg,dict) or "document" not in msg or not msg.get("document",{}).get("thumbnail"):
        raise RuntimeError("Smoke: Telegram did not return a document thumbnail")
    thumbnail=msg["document"]["thumbnail"]
    print(f"Telegram returned document thumbnail: {thumbnail['width']}×{thumbnail['height']}",flush=True)
    if msg.get("reply_markup",{}).get("inline_keyboard")!=buttons:
        raise RuntimeError("Smoke: Telegram keyboard differs from requested layout")
    # Synthetic test callback, never writes a real event. The Worker performs
    # a real Telegram editMessageCaption against this test message.
    chat_id=int(os.environ["TELEGRAM_CHAT_ID"])
    print("Smoke: send response chat matches configured ID =",str(msg.get("chat",{}).get("id"))==str(chat_id),flush=True)
    # Construct explicitly from the authorized destination and returned message ID.
    # Do not pass unrelated fields supplied by sendDocument.
    message={"chat":{"id":str(os.environ["TELEGRAM_CHAT_ID"])},"message_id":msg["message_id"],"caption":msg["caption"],"caption_entities":msg.get("caption_entities",[])}
    headers={"X-Telegram-Bot-Api-Secret-Token":secret}
    probe=requests.post(HOST+"/telegram",headers=headers,json={},timeout=20)
    if probe.status_code!=200:
        raise RuntimeError(f"Smoke: signed probe rejected HTTP {probe.status_code}")
    r=requests.post(HOST+"/telegram",headers=headers,json={"callback_query":{"id":"synthetic-garden-smoke","data":"s:"+TEST_ID,"from":{"id":str(os.environ["TELEGRAM_CHAT_ID"])},"message":message}},timeout=30)
    if r.status_code!=200 or r.text!="Test OK":
        raise RuntimeError(f"Smoke: Worker edit failed HTTP {r.status_code}")
    if state_sha()!=before:
        raise RuntimeError("Smoke: garden history changed during test")
    print("Live Telegram caption edit: succeeded; garden history SHA unchanged",flush=True)
    # A second, inert-for-care test card lets the owner inspect and optionally
    # tap the actual button layout. The same reserved ID never writes history.
    preview=send_plant_to_telegram(md_escape("🧪 ТЕСТ — кнопки, без записи ухода")+"\n"+plant_card(plant,"💧 "+plant["waterCheck"],"🧪 Подкормка: не назначена"),buttons,plant["id"])
    if not isinstance(preview,dict) or not preview.get("document",{}).get("thumbnail"):
        raise RuntimeError("Smoke: preview delivery failed")
    print("Interactive preview delivered (test only)",flush=True)
