"""Presentation only; scheduler's existing due rules remain authoritative."""
from datetime import date, timedelta
from send_tasks import md_escape, watering_interval


def next_water_check(plant, reminder_day):
    """First date satisfying the existing season-dependent watering interval."""
    start = date.fromisoformat(reminder_day)
    for elapsed in range(1, 367):
        day = start + timedelta(days=elapsed)
        if elapsed >= watering_interval(plant, day.month):
            return day.isoformat()
    raise ValueError("Watering interval exceeds supported range")


def plant_card(plant, primary, feed_info=None):
    lines = [f"*{md_escape(plant['name'])}*", md_escape(primary)]
    if feed_info:
        lines.append(md_escape(feed_info))
    # Telegram captions have 1024 characters after entity parsing; reserve
    # ample room for the appended status/date. Existing instructions are short.
    if len("\n".join(lines)) > 850:
        raise ValueError("Plant caption exceeds safe budget")
    return "\n".join(lines)
