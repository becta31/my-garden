import os
import time
import requests

MODEL = "openrouter/free"
URL = "https://openrouter.ai/api/v1/chat/completions"
FALLBACK = (
    "Резервный совет (без ИИ): проверь влажность грунта с учётом "
    "вида растения перед поливом. Не оставляй лишнюю воду в поддоне."
)


def get_ai_comment(prompt: str):
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        print("AI debug: OPENROUTER_API_KEY missing; using fallback")
        return FALLBACK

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
        "max_tokens": 256,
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
    return FALLBACK
