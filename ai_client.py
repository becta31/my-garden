import os
import json
from datetime import datetime
from zoneinfo import ZoneInfo
import time
import requests

MODEL = "openrouter/free"
URL = "https://openrouter.ai/api/v1/chat/completions"
FALLBACK = (
    "Резервный совет (без ИИ): проверь влажность грунта с учётом "
    "вида растения перед поливом. Не оставляй лишнюю воду в поддоне."
)


def fallback_advice(prompt):
    # The inventory is serialized on one line by send_tasks.build_ai_prompt.
    try:
        inventory = json.loads(prompt.split(
            "Растения и утверждённый план на сегодня:\n", 1
        )[1].splitlines()[0])
        tips = []
        month = datetime.now(ZoneInfo("Europe/Moscow")).month
        for plant in inventory:
            name = plant["name"]
            stage = plant.get("stage")
            category = plant.get("category")
            if stage in ("dormant", "покой"):
                tip = "проверь условия покоя; не стимулируй рост подкормкой."
            elif stage == "bloom":
                tip = "осмотри бутоны и цветки, защищай от сквозняка."
            elif category == "orchid":
                tip = "осмотри видимые корни и проверь, нет ли застоя воды."
            elif category in ("succulent", "adenium", "cactus"):
                tip = "проверь освещение и признаки вытягивания побегов."
            elif month in (12, 1, 2):
                tip = "проверь освещение и защиту от холодного стекла."
            else:
                tip = "осмотри листья на признаки вредителей и повреждений."
            tips.append(f"{name}: {tip}")
        if tips:
            day = datetime.now(ZoneInfo("Europe/Moscow")).date().toordinal()
            return "Резервный совет (без ИИ): " + tips[day % len(tips)]
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        pass
    return FALLBACK


def get_ai_comment(prompt: str):
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        print("AI debug: OPENROUTER_API_KEY missing; using fallback")
        return fallback_advice(prompt)

    payload = {
        "model": MODEL,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Ты бот-агроном. Дай одну короткую практическую фразу "
                    "на русском языке по уходу за комнатными растениями. "
                    "Не назначай полив только по уличной погоде. "
                    "Учитывай вид растения и влажность грунта."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_tokens": 1024,
        "reasoning": {"enabled": False},
    }

    for attempt in range(2):
        delay = 2
        try:
            response = requests.post(
                URL,
                headers={"Authorization": f"Bearer {api_key}"},
                json=payload,
                timeout=20,
            )
            status = response.status_code
            print(f"AI debug: attempt={attempt + 1}, status={status}")
            if status != 200:
                try:
                    error = response.json().get("error") or {}
                    print(f"AI debug: error_code={error.get('code')}")
                except (ValueError, AttributeError):
                    pass
                if status not in (408, 429, 500, 502, 503, 504):
                    break
                retry_after = response.headers.get("Retry-After")
                if retry_after:
                    try:
                        delay = max(2, int(retry_after))
                    except ValueError:
                        break
                    if delay > 10:
                        break
            else:
                data = response.json()
                choices = data.get("choices") or []
                choice = choices[0] if choices else {}
                usage = data.get("usage") or {}
                details = usage.get("completion_tokens_details") or {}
                print(f"AI debug: model={data.get('model')}, "
                      f"finish_reason={choice.get('finish_reason')}, "
                      f"prompt_tokens={usage.get('prompt_tokens')}, "
                      f"completion_tokens={usage.get('completion_tokens')}, "
                      f"reasoning_tokens={details.get('reasoning_tokens')}")
                if data.get("error") or choice.get("error"):
                    print("AI debug: API error in response body")
                else:
                    content = (choice.get("message") or {}).get("content")
                    if isinstance(content, str) and content.strip():
                        print("AI debug: advice generated")
                        return content.strip()
                    print("AI debug: empty advice")
        except (requests.RequestException, ValueError, TypeError, AttributeError) as exc:
            print(f"AI error: {type(exc).__name__}")
        if attempt == 0:
            time.sleep(delay)

    print("AI debug: using fallback")
    return fallback_advice(prompt)
