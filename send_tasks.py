from telegram_client import send_to_telegram
from weather import get_weather
from storage import (
    load_history,
    save_history,
    load_feed_history,
    save_feed_history,
    load_last_temp,
    save_last_temp,
)
from rules import build_plant_block
from ai_client import get_ai_comment

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import json
import os
import sys

PLANTS_FILE = "plants.json"
VALID_STAGES = {"foliage", "bloom", "dormant", "recover", "покой", "восстановление"}
VALID_CONDITIONS = {"buds", "flower_spike", "active_growth"}


def md_escape(text) -> str:
    if text is None:
        return ""
    s = str(text)
    s = s.replace("\\", "\\\\")
    for char in '_*[]()~`>#+-=|{}.!':
        s = s.replace(char, f'\\{char}')
    return s


def check_file_exists(filepath):
    if not os.path.exists(filepath):
        print(f"ERROR: Файл не найден: {filepath}")
        sys.exit(1)


def validate_feed(plant_name: str, feed: dict, index: int):
    if not isinstance(feed, dict):
        raise ValueError(f"{plant_name}: feeds[{index}] должен быть объектом")

    feed_id = feed.get("id")
    if not isinstance(feed_id, str) or not feed_id.strip():
        raise ValueError(f"{plant_name}: feeds[{index}].id обязателен и должен быть строкой")

    feed_name = feed.get("name")
    if not isinstance(feed_name, str) or not feed_name.strip():
        raise ValueError(f"{plant_name}: feeds[{index}].name обязателен и должен быть строкой")

    interval_days = feed.get("intervalDays")
    if not isinstance(interval_days, int) or interval_days <= 0:
        raise ValueError(f"{plant_name}: feeds[{index}].intervalDays должен быть целым числом > 0")

    months = feed.get("months", [])
    if months is not None:
        if not isinstance(months, list):
            raise ValueError(f"{plant_name}: feeds[{index}].months должен быть списком")
        for month in months:
            if not isinstance(month, int) or month < 1 or month > 12:
                raise ValueError(f"{plant_name}: feeds[{index}].months содержит недопустимый месяц {month}")

    only_stages = feed.get("onlyStages", [])
    if only_stages is not None:
        if not isinstance(only_stages, list):
            raise ValueError(f"{plant_name}: feeds[{index}].onlyStages должен быть списком")
        for stage in only_stages:
            if not isinstance(stage, str) or not stage.strip():
                raise ValueError(f"{plant_name}: feeds[{index}].onlyStages содержит некорректное значение")

    conditions = feed.get("conditions", [])
    if conditions is not None:
        if not isinstance(conditions, list):
            raise ValueError(f"{plant_name}: feeds[{index}].conditions должен быть списком")
        for cond in conditions:
            if not isinstance(cond, str) or not cond.strip():
                raise ValueError(f"{plant_name}: feeds[{index}].conditions содержит некорректное значение")
            if cond.strip().lower() not in VALID_CONDITIONS:
                raise ValueError(f"{plant_name}: feeds[{index}].conditions содержит неизвестное условие '{cond}'")


def season_for_month(month):
    if month in (11, 12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    return "autumn"


def watering_interval(plant, month):
    config = plant.get("watering", {})
    fallback = plant.get("waterFreq", 7)
    if plant.get("stage", "").strip().lower() in ("dormant", "покой"):
        return config.get("dormantIntervalDays", fallback)
    return config.get("checkIntervalDays", {}).get(season_for_month(month), fallback)


def validate_plant(plant: dict, index: int):
    if not isinstance(plant, dict):
        raise ValueError(f"plants[{index}] должен быть объектом")

    plant_id = plant.get("id")
    if not isinstance(plant_id, str) or not plant_id.strip():
        raise ValueError(f"plants[{index}].id обязателен и должен быть строкой")

    name = plant.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"plants[{index}].name обязателен и должен быть строкой")

    water_freq = plant.get("waterFreq")
    if not isinstance(water_freq, int) or water_freq <= 0:
        raise ValueError(f"{name}: waterFreq должен быть целым числом > 0")

    config = plant.get("watering")
    if config is not None:
        if not isinstance(config, dict):
            raise ValueError(f"{name}: watering должен быть объектом")
        seasonal = config.get("checkIntervalDays")
        if not isinstance(seasonal, dict) or set(seasonal) != {"winter", "spring", "summer", "autumn"}:
            raise ValueError(f"{name}: необходимы четыре сезонных интервала")
        for value in [*seasonal.values(), config.get("dormantIntervalDays")]:
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name}: интервал проверки должен быть целым числом > 0")

    stage = plant.get("stage")
    if not isinstance(stage, str) or not stage.strip():
        raise ValueError(f"{name}: stage обязателен и должен быть строкой")
    if stage.strip().lower() not in VALID_STAGES:
        raise ValueError(f"{name}: неизвестная стадия '{stage}'")

    flags = plant.get("flags", {})
    if flags is not None and not isinstance(flags, dict):
        raise ValueError(f"{name}: flags должен быть объектом")

    feeds = plant.get("feeds", [])
    if feeds is None:
        feeds = []
    if not isinstance(feeds, list):
        raise ValueError(f"{name}: feeds должен быть списком")

    seen_feed_ids = set()
    for feed_index, feed in enumerate(feeds):
        validate_feed(name, feed, feed_index)
        feed_id = feed.get("id", "").strip().lower()
        if feed_id in seen_feed_ids:
            raise ValueError(f"{name}: дублирующийся id подкормки '{feed.get('id')}'")
        seen_feed_ids.add(feed_id)


def validate_plants(plants):
    if not isinstance(plants, list):
        raise ValueError("plants.json должен содержать список растений")

    seen_ids = set()
    for index, plant in enumerate(plants):
        validate_plant(plant, index)
        plant_id = plant["id"].strip().lower()
        if plant_id in seen_ids:
            raise ValueError(f"Дублирующийся id растения '{plant['id']}'")
        seen_ids.add(plant_id)


def load_plants():
    try:
        with open(PLANTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            plants = data
        elif isinstance(data, dict):
            plants = data.get("plants", [])
            if not plants:
                print("WARNING: plants.json — словарь без ключа 'plants'")
        else:
            plants = []
        validate_plants(plants)
        return plants
    except Exception as e:
        print(f"ERROR: plants.json не загружен — {e}")
        return []


def get_last_event_ts(entry: dict):
    if not isinstance(entry, dict):
        return None
    return entry.get("last_reminded") or entry.get("last_watered")


def parse_iso_dt(value: str):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def days_since_last_reminder(plant_id: str, history: dict, now: datetime) -> int:
    entry = history.get(plant_id, {})
    last = get_last_event_ts(entry)
    if not last:
        return 999
    try:
        last_dt = parse_iso_dt(last)
        if last_dt is None:
            return 999
        return (now.astimezone(ZoneInfo("Europe/Moscow")).date() - last_dt.astimezone(ZoneInfo("Europe/Moscow")).date()).days
    except Exception as e:
        print(f"Ошибка расчёта дней для {plant_id}: {e}")
        return 999


def weather_comment_fallback(weather, month, delta_temp=None):
    if not weather.get("available"):
        return "Погода недоступна — ориентируйся на сухость грунта и состояние листьев."

    temp = weather.get("temp", 0)
    wind = weather.get("wind", 0)

    if delta_temp is not None and abs(delta_temp) >= 8:
        direction = "потепление" if delta_temp > 0 else "похолодание"
        return f"Резкое {direction} ({delta_temp:+}°C)."

    if wind >= 12:
        return "Сильный ветер — растения теряют влагу быстрее."

    if month in (3, 4, 5):
        if temp < 5:
            return "Холодно — поливай только тёплой водой."
        return "Весна — постепенно увеличивай полив."

    return None


def build_weather_line(weather):
    if not weather.get("available"):
        return f"🌡 {md_escape('Погода: нет данных')}\n"
    return f"🌡 {md_escape(str(weather['temp']))}°C \\| 💧 {md_escape(str(weather['hum']))}%\n"


def build_ai_prompt(weather, month, delta_temp, plants, plants_to_remind, due_feeds):
    due_ids = set(plants_to_remind)
    context = [
        {
            "name": plant["name"],
            "category": plant.get("category"),
            "location": plant.get("location"),
            "stage": plant["stage"],
            "flags": plant.get("flags", {}),
            "watering_reminder": plant["id"] in due_ids,
            "care_group": plant.get("careGroup"),
            "water_check": plant.get("waterCheck"),
            "check_interval_days": watering_interval(plant, month),
            "feed_blocked_until": plant.get("feedBlockedUntil"),
            "scheduled_feeds": [
                feed["name"] for feed in plant.get("feeds", []) or []
                if (plant["id"], feed["id"]) in due_feeds
            ],
        }
        for plant in plants
    ]
    parts = [
        f"Месяц в Москве: {month}",
        "Погода на улице (не условия в комнате):",
        json.dumps({key: weather.get(key) for key in
                    ("available", "temp", "hum", "wind", "desc")}, ensure_ascii=False),
        "Растения и утверждённый план на сегодня:",
        json.dumps(context, ensure_ascii=False),
        "Выбери одно или два конкретных растения из списка и дай один "
        "короткий практический совет на грамотном русском языке (до 60 слов). "
        "Учитывай стадию развития, сезон и указанное размещение. "
        "Не выдумывай температуру комнаты, влажность грунта или состояние корней. "
        "Напоминание о поливе означает проверку грунта, не обязательный полив. Не назначай дополнительный полив или подкормку вне плана. "
        "Если полив не запланирован, предложи осмотр, контроль света, "
        "защиту от сквозняка или другую подходящую проверку без полива. "
        "Не используй Markdown, заголовки и общие фразы.",
    ]
    if delta_temp is not None and weather.get("available"):
        parts.append(f"Изменение уличной температуры: {delta_temp:+}°C")
    return "\n".join(parts)


def main():
    check_file_exists(PLANTS_FILE)

    plants = load_plants()
    if not plants:
        print("ERROR: Список растений пуст.")
        return

    history = load_history()
    feed_history = load_feed_history()
    weather = get_weather()
    last_temp = load_last_temp()

    current_temp = weather.get("temp")
    delta_temp = None
    if current_temp is not None and last_temp is not None:
        delta_temp = current_temp - last_temp

    save_last_temp(current_temp)

    now_utc = datetime.now(timezone.utc)
    now_iso = now_utc.isoformat()
    now_moscow = now_utc.astimezone(ZoneInfo("Europe/Moscow"))
    today_str = now_moscow.strftime("%d.%m")

    text_parts = [f"🌿 *ПЛАН САДА — {md_escape(today_str)}*\n"]
    text_parts.append(build_weather_line(weather))
    season_label = {"winter": "зима", "spring": "весна", "summer": "лето", "autumn": "осень"}[season_for_month(now_moscow.month)]
    text_parts.append(f"Режим: {season_label}\n\n")

    plants_to_remind = []
    due_feeds_to_mark = []

    for plant in plants:
        if not isinstance(plant, dict):
            continue

        plant_id = plant.get("id", plant.get("name", "unknown"))
        water_freq = watering_interval(plant, now_moscow.month)

        if days_since_last_reminder(plant_id, history, now_utc) < water_freq:
            continue

        block, due_feeds = build_plant_block(plant, feed_history, now_utc, md_escape, parse_iso_dt)
        plants_to_remind.append(plant_id)
        text_parts.append(block)
        text_parts.append("\n\n")

        for feed_id in due_feeds:
            if feed_id:
                due_feeds_to_mark.append((plant_id, feed_id))

    ai_comment = get_ai_comment(
        build_ai_prompt(weather, now_moscow.month, delta_temp, plants,
                        plants_to_remind, due_feeds_to_mark)
    )
    comment = ai_comment or weather_comment_fallback(weather, now_moscow.month, delta_temp)
    if comment:
        text_parts.insert(2, f"🤖 _{md_escape(comment)}_\n\n")

    if not plants_to_remind:
        text_parts.append("✅ Проверка полива сегодня не запланирована\\. Отдыхаем\\!")

    message = "".join(text_parts).rstrip()

    if send_to_telegram(message):
        for pid in plants_to_remind:
            if pid not in history or not isinstance(history[pid], dict):
                history[pid] = {}
            history[pid]["last_reminded"] = now_iso

        save_history(history)
        print(f"✅ Готово. Напоминаний по поливу: {len(plants_to_remind)}.")
        print(f"✅ Предложено подкормок (не отмечены выполненными): {len(due_feeds_to_mark)}.")
    else:
        print("❌ Сообщение не отправлено. История полива и подкормок не обновлялась.")


if __name__ == "__main__":
    main()
