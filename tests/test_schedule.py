import unittest,json
from datetime import datetime,timezone
from send_tasks import validate_plants,watering_interval,season_for_month,parse_iso_dt
from rules import get_feed_due_status
from interactive import due_override,effective_history
class Regression(unittest.TestCase):
 def setUp(self):
  with open('plants.json') as f:
   self.plants=json.load(f)['plants']
 def test_all_14_groups_all_months(self):
  validate_plants(self.plants)
  self.assertEqual(len(self.plants),14)
  for p in self.plants:
   for month in range(1,13):
    config=p['watering']
    expected=config['dormantIntervalDays'] if p['stage'] in ('dormant','покой') else config['checkIntervalDays'][season_for_month(month)]
    self.assertEqual(watering_interval(p,month),expected)
 def test_osmocote(self):
  blocked=[p for p in self.plants if p.get('feedBlockedUntil')]
  self.assertEqual(len(blocked),5)
  for p in blocked:
   for f in p['feeds']:
    self.assertFalse(get_feed_due_status(p,f,{},datetime(2027,3,11,8,tzinfo=timezone.utc),parse_iso_dt)['due'])
 def test_override(self):
  s={'deferrals':{'water:x':'2026-12-12'}}
  self.assertFalse(due_override(s,'water:x','2026-12-11',True))
  self.assertTrue(due_override(s,'water:x','2026-12-12',False))
 def test_legacy(self):
  h,f=effective_history({'x':{'last_reminded':'2026-12-10'}},{},{'reminders':{},'waterings':[],'feedings':[]})
  self.assertEqual(h['x'],{'last_reminded':'2026-12-10'})
if __name__=='__main__':unittest.main()
