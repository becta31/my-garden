"""Presentation only; scheduler's existing due rules remain authoritative."""
from datetime import date, timedelta
from urllib.parse import urlencode
from send_tasks import md_escape, season_for_month, watering_interval

CARD_ENDPOINT = "https://my-garden-bot.becta31.workers.dev/card"
SEASON_TITLES = {
    "winter": "Зимний режим",
    "spring": "Весенний режим",
    "summer": "Летний режим",
    "autumn": "Осенний режим",
}


def next_water_check(plant, reminder_day):
    """First date satisfying the existing season-dependent watering interval."""
    start = date.fromisoformat(reminder_day)
    for elapsed in range(1, 367):
        day = start + timedelta(days=elapsed)
        if elapsed >= watering_interval(plant, day.month):
            return day.isoformat()
    raise ValueError("Watering interval exceeds supported range")


def season_title(month, prefix=None):
    base = SEASON_TITLES[season_for_month(month)]
    return f"{prefix} · {base}" if prefix else base


def card_description(primary, feed_info=None):
    lines = [str(primary).strip()]
    if feed_info:
        lines.append(str(feed_info).strip())
    text = "\n".join(line for line in lines if line)
    if len(text) > 700:
        raise ValueError("Plant card description exceeds safe budget")
    return text


def card_preview_url(plant_id, title, description, cache_key=None):
    params = {"p": plant_id, "t": title, "d": description}
    if cache_key:
        params["v"] = str(cache_key)
    return f"{CARD_ENDPOINT}?{urlencode(params)}"


def plant_card(plant, primary, feed_info=None):
    lines = [f"*{md_escape(plant['name'])}*", md_escape(primary)]
    if feed_info:
        lines.append(md_escape(feed_info))
    # Telegram captions have 1024 characters after entity parsing; reserve
    # ample room for the appended status/date. Existing instructions are short.
    if len("\n".join(lines)) > 850:
        raise ValueError("Plant caption exceeds safe budget")
    return "\n".join(lines)


def water_card_description(p, info):
    watering=p.get('watering',{})
    amount=watering.get('volumeMl')
    pots=watering.get('potVolumesMl')
    volume=p.get('soilVolumeLiters')
    detail=''
    if volume is not None:
        detail='\nГрунт: '+(' + '.join(str(v) for v in pots) if pots else str(round(volume*1000)))+' мл.'
    if amount:
        detail+='\nПолив при необходимости: '+str(amount['min'])+'–'+str(amount['max'])+' мл'+(' на горшок' if pots else '')+' (ориентир).'
    elif watering.get('volumeMode')=='flush':
        detail+='\nПролить субстрат при необходимости, дать воде стечь.'
    elif watering.get('volumeMode')=='dormant':
        detail+='\nВ покое фиксированный объём не назначается.'
    return card_description('💧 '+p['waterCheck']+detail,info)


def blocked_feed_description(until):
    day = date.fromisoformat(until).strftime('%d.%m.%Y')
    return f'🧪 Подкормка не требуется до {day} включительно (Osmocote).'
