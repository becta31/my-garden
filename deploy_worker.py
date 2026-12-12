"""Deployment in GitHub Actions: secrets never enter repository or stdout."""
import os, json, secrets, sys, time, socket, ssl, http.client, ipaddress
import tomllib
import requests
HOST='https://my-garden-bot.becta31.workers.dev'
SCRIPT='https://api.cloudflare.com/client/v4/accounts/a77931f109408cf3463f879a372314f8/workers/scripts/my-garden-bot'
REMINDER_CRON='0,3,6,9,12 8 * * *'


def configure_schedule():
    with open('wrangler.toml', 'rb') as config:
        triggers = set(tomllib.load(config).get('triggers', {}).get('crons', []))
    if triggers - {REMINDER_CRON}:
        raise RuntimeError('Unexpected garden cron in wrangler.toml')
    headers = {'Authorization': 'Bearer '+os.environ['CLOUDFLARE_API_TOKEN']}
    url = SCRIPT+'/schedules'

    def schedules(response):
        if not response.ok or not response.json().get('success'):
            raise RuntimeError(f'Cloudflare schedules API failed HTTP {response.status_code}')
        return {entry['cron'] for entry in response.json()['result']['schedules']}

    current = schedules(requests.get(url, headers=headers, timeout=30))
    desired = (current - {REMINDER_CRON}) | triggers
    if current != desired:
        schedules(requests.put(url, headers=headers, json=[{'cron': cron} for cron in sorted(desired)], timeout=30))
        if schedules(requests.get(url, headers=headers, timeout=30)) != desired:
            raise RuntimeError('Cloudflare did not persist the requested Cron Triggers')
    print('Cloudflare verified Cron Triggers:', ', '.join(sorted(desired)) or '(none)', flush=True)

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
    metadata['observability']={'logs':{'enabled':True,'invocation_logs':True,'persist':True}}
    url=SCRIPT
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
    webhook_data={'url':HOST+'/telegram','secret_token':secret,'allowed_updates':['callback_query']}
    for attempt in range(4):
        for rate_attempt in range(5):
            response=requests.post(tg+'setWebhook',json=webhook_data,timeout=20)
            if response.status_code!=429:
                break
            delay=int(response.json().get('parameters',{}).get('retry_after',1))
            print(f'Telegram rate limit: retry in {max(2,delay+1)}s',flush=True)
            time.sleep(max(2,delay+1))
        try:
            validate_telegram(response,'setWebhook')
            break
        except RuntimeError as e:
            if 'Failed to resolve host' not in str(e):
                raise
            if attempt < 2:
                print(f'Telegram DNS resolution retry {attempt+1}/2',flush=True)
                time.sleep(10 * (attempt+1))
                continue
            if attempt==3:
                raise
            # Telegram supports ip_address; use a currently published public A record,
            # while preserving the URL hostname, TLS certificate verification and SNI.
            host=HOST.split('://',1)[1]
            records=requests.get('https://cloudflare-dns.com/dns-query',params={'name':host,'type':'A'},headers={'Accept':'application/dns-json'},timeout=15).json()
            candidates=[x['data'] for x in records.get('Answer',[]) if x.get('type')==1 and ipaddress.ip_address(x['data']).is_global]
            for ip in candidates:
                try:
                    with socket.create_connection((ip,443),timeout=10) as sock:
                        with ssl.create_default_context().wrap_socket(sock,server_hostname=host) as tls:
                            tls.sendall(f'GET /health HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n'.encode())
                            check=http.client.HTTPResponse(tls)
                            check.begin()
                            if check.status==200 and json.loads(check.read()).get('configured'):
                                webhook_data['ip_address']=ip
                                break
                except (OSError, ValueError, http.client.HTTPException):
                    continue
            if 'ip_address' not in webhook_data:
                raise RuntimeError('No DNS A record passed direct HTTPS verification')
            print('Telegram DNS fallback: verified current Worker A record with TLS',flush=True)
    info=requests.get(tg+'getWebhookInfo',timeout=20)
    if not info.ok or info.json().get('result',{}).get('url')!=HOST+'/telegram':
        raise RuntimeError('Webhook verification failed')
    print('Telegram webhook configured and verified')
    if os.getenv('RUN_NOTIFICATION_SMOKE')=='true':
        from smoke_notification import run_smoke
        run_smoke(secret)
    if os.getenv('RUN_SCHEDULER_PROBE')=='true':
        endpoint = HOST+'/internal/schedule-probe'
        if requests.post(endpoint, timeout=20).status_code != 403:
            raise RuntimeError('Unsigned scheduler probe was not rejected')
        probe = requests.post(endpoint, headers={'X-Telegram-Bot-Api-Secret-Token':secret}, timeout=30)
        if probe.status_code != 204:
            raise RuntimeError(f'Scheduler probe failed HTTP {probe.status_code}')
        print('Cloudflare dispatched the test workflow via GitHub API', flush=True)
if __name__=='__main__':
    try:
        if sys.argv[1:] == ['--schedule-only']:
            configure_schedule()
        else:
            run()
    except Exception as e:
        # requests exceptions can include URLs containing credentials.
        print(str(e) if type(e) is RuntimeError else type(e).__name__,file=sys.stderr)
        sys.exit(1)
