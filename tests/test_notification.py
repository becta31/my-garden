import json, unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch, Mock
from interactive import make_buttons, send_task
from send_tasks import watering_interval
from notification_format import (
    next_water_check,
    plant_card,
    season_title,
    card_description,
    card_preview_url,
)
from telegram_client import send_plant_to_telegram


class NotificationTests(unittest.TestCase):
    def setUp(self):
        self.plants = json.loads(Path("plants.json").read_text())["plants"]

    def test_all_assets(self):
        files = list(Path("assets/thumbs").glob("*.jpg"))
        self.assertEqual({f.stem for f in files}, {p["id"] for p in self.plants})
        self.assertEqual(len(files), 14)
        for f in files:
            data = f.read_bytes()
            self.assertEqual(data[:2], b"\xff\xd8")
            self.assertLess(len(data), 200000)
            pos = data.index(b"\xff\xc0")
            self.assertEqual(int.from_bytes(data[pos + 5 : pos + 7], "big"), 64)
            self.assertEqual(int.from_bytes(data[pos + 7 : pos + 9], "big"), 64)

    def test_all_card_photos(self):
        files = list(Path("assets/cards").glob("*.jpg"))
        self.assertEqual({f.stem for f in files}, {p["id"] for p in self.plants})
        self.assertEqual(len(files), 14)
        for f in files:
            data = f.read_bytes()
            self.assertEqual(data[:2], b"\xff\xd8")
            self.assertLess(len(data), 200000)
            pos = data.index(b"\xff\xc0")
            self.assertEqual(int.from_bytes(data[pos + 5 : pos + 7], "big"), 256)
            self.assertEqual(int.from_bytes(data[pos + 7 : pos + 9], "big"), 256)

    def test_buttons(self):
        r = "a" * 24
        rows = make_buttons(["w", "m", "s"], r)
        self.assertEqual(
            [[b["text"] for b in row] for row in rows],
            [["Полил", "Грунт влажный"], ["Отложить до завтра"]],
        )
        self.assertEqual(
            [[b["text"] for b in row] for row in make_buttons(["f", "s"], r)],
            [["Подкормил"], ["Отложить до завтра"]],
        )
        for actions in (["w", "m", "s"], ["o", "s"]):
            self.assertNotIn(
                "Подкормил", [b["text"] for row in make_buttons(actions, r) for b in row]
            )

    def test_next_water_check_matches_scheduler(self):
        for p in self.plants:
            for m in range(1, 13):
                start = date(2026, m, 25)
                due = date.fromisoformat(next_water_check(p, start.isoformat()))
                self.assertGreaterEqual((due - start).days, watering_interval(p, due.month))
                for i in range(1, (due - start).days):
                    self.assertLess(
                        i, watering_interval(p, (start + timedelta(days=i)).month)
                    )

    def test_card_compact(self):
        for p in self.plants:
            card = plant_card(p, "💧 " + p["waterCheck"], "🧪 Подкормка: не назначена")
            self.assertEqual(len(card.splitlines()), 3)
            self.assertLess(len(card), 850)
            desc = card_description("💧 " + p["waterCheck"], "🧪 Подкормка: не назначена")
            url = card_preview_url(p["id"], season_title(12), desc, cache_key="2026-12-12")
            self.assertIn(f"p={p['id']}", url)
            self.assertLess(len(url), 1800)

    @patch.dict("os.environ", {"TELEGRAM_TOKEN": "test", "TELEGRAM_CHAT_ID": "1"})
    @patch("telegram_client.requests.post")
    def test_send_plant_uses_link_preview(self, post):
        post.return_value = Mock(ok=True)
        post.return_value.json.return_value = {"ok": True, "result": {"message_id": 7}}
        url = card_preview_url("violets", "Зимний режим", "💧 Проверить грунт")
        self.assertEqual(
            send_plant_to_telegram(
                "💧 Полив и проверка грунта",
                make_buttons(["w", "m", "s"], "a" * 24),
                "violets",
                preview_url=url,
            ),
            {"message_id": 7},
        )
        endpoint, kwargs = post.call_args.args[0], post.call_args.kwargs
        self.assertTrue(endpoint.endswith("/sendMessage"))
        self.assertNotIn("files", kwargs)
        self.assertEqual(
            kwargs["json"]["link_preview_options"],
            {"url": url, "prefer_small_media": True, "show_above_text": True},
        )

    @patch("interactive.reserve", return_value="a" * 24)
    def test_reservation_metadata(self, reserve):
        send = Mock(return_value=True)
        self.assertTrue(
            send_task(
                "violets",
                "water:violets",
                "2026-12-12",
                ["w", "m", "s"],
                "💧 Полив и проверка грунта",
                send,
                None,
                {"nextCheck": "2026-12-15"},
                preview_url="https://my-garden-bot.becta31.workers.dev/card?p=violets",
            )
        )
        self.assertEqual(reserve.call_args.args[-1], {"nextCheck": "2026-12-15"})
        self.assertEqual(
            send.call_args.kwargs["preview_url"],
            "https://my-garden-bot.becta31.workers.dev/card?p=violets",
        )
