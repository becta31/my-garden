"""Deployment in GitHub Actions: secrets never enter repository or stdout."""
import os, json, secrets, sys, time
import requests
HOST='https://my-garden-bot.becta31.workers.dev'
def run():
    names=['CLOUDFLARE_API_TOKEN','GARDEN_GITHUB_TOKEN','TELEGRAM_TOKEN','TELEGRAM_CHAT_ID']
    if any(not os.environ.get(x) for x in names):
        raise RuntimeError('Required deployment secrets missing')
    tg='https://api.telegram.org/bot'+os.environ['TELEGRAM_TOKEN']+'/'
    def validate_telegram(response, method):
        try:
            payload=response.json()
        except ValueError:
            raise RuntimeError(f'Telegram {method}: HTTP {response.status_code}, non-JSON response')
        if not response.ok or not payload.get('ok'):
            description=str(payload.get('description','')).replace(os.environ['TELEGRAM_TOKEN'],'[REDACTED]')
            raise RuntimeError(f'Telegram {method}: HTTP {response.status_code}, {description[:200]}')
        return payload
    validate_telegram(requests.get(tg+'getMe',timeout=20),'getMe')
    print('Telegram bot token verified')
    secret=secrets.token_urlsafe(40)
    bindings={'GITHUB_TOKEN':os.environ['GARDEN_GITHUB_TOKEN'],'TELEGRAM_TOKEN':os.environ['TELEGRAM_TOKEN'],'TELEGRAM_CHAT_ID':os.environ['TELEGRAM_CHAT_ID'],'WEBHOOK_SECRET':secret}
    metadata={'main_module':'worker.mjs','compatibility_date':'2026-12-11','bindings':[{'name':k,'type':'secret_text','text':v} for k,v in bindings.items()]}
    url='https://api.cloudflare.com/client/v4/accounts/a77931f109408cf3463f879a372314f8/workers/scripts/my-garden-bot'
    with open('worker.mjs','rb') as code:
        r=requests.put(url,headers={'Authorization':'Bearer '+os.environ['CLOUDFLARE_API_TOKEN']},files={'metadata':(None,json.dumps(metadata),'application/json'),'worker.mjs':('worker.mjs',code,'application/javascript+module')},timeout=60)
    if not r.ok or not r.json().get('success'):
        raise RuntimeError(f'Cloudflare deployment failed HTTP {r.status_code}')
    print('Cloudflare deployment OK')
    for attempt in range(12):
        try:
            health=requests.get(HOST+'/health',timeout=20)
            if health.ok and health.json().get('configured'):
                probe=requests.post(HOST+'/telegram',json={},headers={'X-Telegram-Bot-Api-Secret-Token':secret},timeout=20)
                if probe.status_code==200:
                    break
        except (requests.RequestException, ValueError):
            pass
        time.sleep(5)
    else:
        raise RuntimeError('Worker health/secret readiness failed after retries')
    denied=requests.post(HOST+'/telegram',json={},timeout=20)
    if denied.status_code!=403:
        raise RuntimeError('Unauthorized webhook was not rejected')
    print('Worker health and unauthorized request OK')
    tg='https://api.telegram.org/bot'+bindings['TELEGRAM_TOKEN']+'/'
    for attempt in range(6):
        response=requests.post(tg+'setWebhook',json={'url':HOST+'/telegram','secret_token':secret,'allowed_updates':['callback_query']},timeout=20)
        try:
            validate_telegram(response,'setWebhook')
            break
        except RuntimeError as e:
            if 'Failed to resolve host' not in str(e) or attempt==5:
                raise
            print(f'Telegram DNS resolution retry {attempt+1}/5',flush=True)
            time.sleep(15 * (attempt+1))
    info=requests.get(tg+'getWebhookInfo',timeout=20)
    if not info.ok or info.json().get('result',{}).get('url')!=HOST+'/telegram':
        raise RuntimeError('Webhook verification failed')
    print('Telegram webhook configured and verified')
if __name__=='__main__':
    try:
        run()
    except Exception as e:
        # requests exceptions can include URLs containing credentials.
        print(str(e) if type(e) is RuntimeError else type(e).__name__,file=sys.stderr)
        sys.exit(1)
