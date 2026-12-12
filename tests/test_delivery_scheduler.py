import os
import unittest
from copy import deepcopy
from datetime import datetime
from unittest.mock import Mock, patch

import requests

import interactive_tasks
from scheduler import Broadcast, WindowClosed, delivery_day
from telegram_client import DeliveryRejected, DeliveryUncertain, send_scheduled_message


def instant(hhmmss):
    return datetime.fromisoformat(f"2026-12-12T{hhmmss}+00:00")


class TimeGateTest(unittest.TestCase):
    def test_moscow_window(self):
        for stamp in ("00:54:56", "07:59:59", "08:15:00", "21:00:00"):
            self.assertIsNone(delivery_day(instant(stamp)))
        for stamp in ("08:00:00", "08:14:59"):
            self.assertEqual(delivery_day(instant(stamp)), "2026-12-12")

    @patch("interactive_tasks.read_state")
    @patch("interactive_tasks.datetime")
    def test_night_or_delayed_payload_never_reads_or_writes(self, clock, read):
        for stamp, day in (("00:54:56", "2026-12-12"), ("08:03:00", "2026-12-11"), ("08:03:00", "")):
            with patch.dict(os.environ, {"SCHEDULE_DAY": day}):
                clock.now.return_value = instant(stamp)
                interactive_tasks.main()
        read.assert_not_called()

    @patch.dict(os.environ, {"TELEGRAM_TOKEN": "test", "TELEGRAM_CHAT_ID": "42"})
    @patch("telegram_client.requests.post")
    def test_window_rechecked_before_card_fallback(self, post):
        post.return_value = Mock(status_code=400, json=lambda: {"ok": False})
        gate = Mock(side_effect=[None, WindowClosed()])
        with self.assertRaises(WindowClosed):
            send_scheduled_message("card", gate, preview_url="https://example.test/card")
        post.assert_called_once()

    @patch.dict(os.environ, {"TELEGRAM_TOKEN": "test", "TELEGRAM_CHAT_ID": "42"})
    @patch("telegram_client.requests.post")
    def test_classifies_response_without_exposing_secrets(self, post):
        post.return_value = Mock(status_code=429, json=lambda: {"ok": False})
        with self.assertRaises(DeliveryRejected):
            send_scheduled_message("card", Mock())
        post.side_effect = requests.ReadTimeout
        with self.assertRaises(DeliveryUncertain):
            send_scheduled_message("card", Mock())


class DeliveryJournalTest(unittest.TestCase):
    def setUp(self):
        self.state = {"reminders": {}, "waterings": [{"at": "test fixture"}], "feedings": [], "deferrals": {}}
        self.broadcast = Broadcast("2026-12-12")
        for target in ("scheduler.mutate", "interactive.mutate"):
            patcher = patch(target, side_effect=lambda fn: fn(self.state))
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(self.broadcast, "check_window")
        patcher.start()
        self.addCleanup(patcher.stop)

    def card(self, plant):
        return plant, "water:" + plant, ["w", "m", "s"], plant, None, {}, "https://example.test/card"

    @patch("scheduler.send_scheduled_message")
    def test_retry_resumes_partial_delivery_without_duplicate(self, send):
        care_before = deepcopy(self.state["waterings"])
        cards = [self.card("first"), self.card("second"), self.card("third")]
        send.side_effect = [None, None, DeliveryRejected("retry"), None, None]
        with self.assertRaises(RuntimeError):
            self.broadcast.deliver("header", cards)
        self.broadcast.deliver("header", cards)
        self.assertEqual([call.args[0] for call in send.call_args_list], ["header", "first", "second", "third", "second"])
        self.assertEqual(self.state["waterings"], care_before)
        self.assertEqual(self.state["feedings"], [])
        self.assertTrue(self.state["broadcasts"]["2026-12-12"]["complete"])

    @patch("scheduler.send_scheduled_message")
    def test_uncertain_delivery_keeps_reservation(self, send):
        send.side_effect = [DeliveryUncertain("header"), DeliveryUncertain("card")]
        with self.assertRaises(RuntimeError):
            self.broadcast.deliver("header", [self.card("first")])
        self.broadcast.deliver("header", [self.card("first")])
        self.assertEqual(send.call_count, 2)
        self.assertEqual(self.state["broadcasts"]["2026-12-12"]["header"], "uncertain")
