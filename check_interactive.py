"""Select interactive mode only when the verified webhook is in place."""
import os, requests
def active():
    if os.getenv('INTERACTIVE_ENABLED')=='false':
        return False
    tg='https://api.telegram.org/bot'+os.environ['TELEGRAM_TOKEN']+'/getWebhookInfo'
    r=requests.get(tg,timeout=20)
    if not r.ok or not r.json().get('ok'):
        raise RuntimeError('Telegram getWebhookInfo failed')
    if r.json()['result']['url']!='https://my-garden-bot.becta31.workers.dev/telegram':
        if os.getenv('INTERACTIVE_ENABLED')=='true':
            raise RuntimeError('Expected webhook not registered')
        return False
    r=requests.get('https://my-garden-bot.becta31.workers.dev/health',timeout=20)
    if not r.ok or not r.json().get('configured'):
        raise RuntimeError('Worker unavailable')
    return True
if __name__=='__main__':
    try:
        print('true' if active() else 'false')
    except Exception:
        raise SystemExit('Cannot verify interactive mode')
