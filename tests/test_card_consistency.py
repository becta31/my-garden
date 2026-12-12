import unittest
from unittest.mock import patch
from urllib.parse import urlparse, parse_qs
from notification_format import water_card_description, blocked_feed_description
from smoke_notification import build_smoke_card
from interactive_tasks import daily_comment

class CardConsistencyTests(unittest.TestCase):
    def test_smoke_uses_production_description(self):
        p = {"id":"violets","waterCheck":"Проверить грунт","soilVolumeLiters":1.42,
             "watering":{"volumeMl":{"min":50,"max":100}}}
        _, url = build_smoke_card(p, 12)
        desc = parse_qs(urlparse(url).query)["d"][0]
        self.assertEqual(desc, water_card_description(p, "🧪 Подкормка: не назначена"))
        self.assertIn("1420", desc)
        self.assertIn("50–100", desc)

    def test_empty_day_does_not_call_ai(self):
        with patch("interactive_tasks.get_ai_comment") as ai:
            result = daily_comment([], {}, 12, None, [], [], [])
            ai.assert_not_called()
            self.assertIn("освещения", result)
            self.assertNotIn("полив", result)

    def test_special_volume_modes(self):
        for mode, expected in [("flush","стечь"),("dormant","не назначается")]:
            p = {"waterCheck":"Проверить", "watering":{"volumeMode":mode}}
            self.assertIn(expected, water_card_description(p, None))

    def test_compact_blocked_card(self):
        p = {'id':'violets','waterCheck':'Проверить грунт','soilVolumeLiters':1.42,
             'feedBlockedUntil':'2027-03-11','watering':{'volumeMl':{'min':50,'max':100}}}
        _, url = build_smoke_card(p, 12)
        desc = parse_qs(urlparse(url).query)['d'][0]
        self.assertIn('Полив при необходимости: 50–100 мл (ориентир).', desc)
        self.assertIn('11.03.2027 включительно', desc)
        self.assertEqual(desc, water_card_description(p, blocked_feed_description(p['feedBlockedUntil'])))
        self.assertNotIn('фактическое увлажнение', desc)
