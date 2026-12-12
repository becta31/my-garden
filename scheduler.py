"""Time gate and delivery journal for the daily automatic broadcast."""
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from interactive import mutate, release, reserve, make_buttons
from telegram_client import DeliveryRejected, DeliveryUncertain, send_scheduled_message

MOSCOW = ZoneInfo("Europe/Moscow")


def delivery_day(now):
    local = now.astimezone(MOSCOW)
    if time(11) <= local.time() < time(11, 15):
        return local.date().isoformat()
    return None


class WindowClosed(Exception):
    pass


class Broadcast:
    def __init__(self, day):
        self.day = day

    def check_window(self):
        if delivery_day(datetime.now(timezone.utc)) != self.day:
            raise WindowClosed

    def _change(self, field, value, expected=None):
        def update(state):
            daily = state.setdefault("broadcasts", {}).setdefault(self.day, {})
            if daily.get(field) != expected:
                return None
            if value is None:
                del daily[field]
            else:
                daily[field] = value
            return True

        return mutate(update)

    def send_header(self, text):
        self.check_window()
        if not self._change("header", "reserved"):
            return
        try:
            send_scheduled_message(text, self.check_window, parse_mode="MarkdownV2")
        except (DeliveryRejected, WindowClosed):
            self._change("header", None, expected="reserved")
            raise
        except DeliveryUncertain:
            self._change("header", "uncertain", expected="reserved")
            raise
        self._change("header", "sent", expected="reserved")

    def send_card(self, plant, key, actions, text, feed, presentation, preview_url):
        self.check_window()
        rid = reserve(plant, key, self.day, actions, feed, presentation)
        if rid is None:
            return
        try:
            send_scheduled_message(
                text, self.check_window, buttons=make_buttons(actions, rid), preview_url=preview_url
            )
        except (DeliveryRejected, WindowClosed):
            release(rid)
            raise
        # A lost response leaves the reservation in place. Telegram may have delivered the card.

    def deliver(self, header, tasks):
        errors = []
        for send, args in [(self.send_header, (header,)), *((self.send_card, task) for task in tasks)]:
            try:
                send(*args)
            except WindowClosed:
                print("Automatic delivery window closed")
                return
            except (DeliveryRejected, DeliveryUncertain) as exc:
                errors.append(str(exc))
                print(exc)
        if errors:
            raise RuntimeError(f"Delivery had {len(errors)} error(s)")
        self._change("complete", True)
