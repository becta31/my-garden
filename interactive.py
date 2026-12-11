"""Interactive reminder state: one CAS file, legacy data remains intact."""
import base64, hashlib, json, os
from datetime import timedelta
import requests

URL = 'https://api.github.com/repos/becta31/my-garden/contents/garden_events.json'

def read_state():
    r = requests.get(URL, headers=headers(), params={'ref':'main'}, timeout=20)
    r.raise_for_status()
    obj = r.json()
    return json.loads(base64.b64decode(obj['content'])), obj['sha']

def headers():
    return {'Authorization':'Bearer '+os.environ['GITHUB_TOKEN'], 'Accept':'application/vnd.github+json'}

def mutate(fn):
    for _ in range(5):
        state, sha = read_state()
        result = fn(state)
        if result is None:
            return None
        r = requests.put(URL, headers=headers(), json={'branch':'main','sha':sha,'message':'Garden: reminder state','content':base64.b64encode(json.dumps(state,ensure_ascii=False,indent=2).encode()).decode()},timeout=20)
        if r.ok:
            return result
        if r.status_code not in (409,422):
            raise RuntimeError(f'GitHub write {r.status_code}')
    raise RuntimeError('GitHub conflict retry exhausted')

def reserve(plant, key, day, actions, feed=None, presentation=None):
    rid = hashlib.sha256(f'{key}:{day}'.encode()).hexdigest()[:24]
    def update(state):
        if rid in state['reminders']:
            return None
        state['reminders'][rid] = {'plant':plant,'key':key,'day':day,'actions':actions,'feed':feed}
        if presentation:
            state['reminders'][rid]['presentation'] = presentation
        return rid
    return mutate(update)

def release(rid):
    def update(state):
        task = state['reminders'].get(rid)
        if task and not task.get('result'):
            del state['reminders'][rid]
            return True
    mutate(update)

def effective_history(history, feeds, state):
    for task in state['reminders'].values():
        if task['key'].startswith('water:'):
            entry=history.setdefault(task['plant'],{})
            previous=(entry.get('last_reminded') or '')[:10]
            if task['day'] >= previous:
                entry['last_reminded']=task['day']+'T08:00:00+00:00'
    for event in state['waterings']:
        history.setdefault(event['plant'],{})['last_watered']=event['at']
    for event in state['feedings']:
        feeds.setdefault(event['plant'],{}).setdefault(event['feed'],{})['last_done']=event['at']
    return history, feeds

def due_override(state,key,today,normal):
    if key in state['deferrals']:
        return state['deferrals'][key] <= today
    return normal

def make_buttons(actions, rid):
    labels={'w':'Полил','m':'Грунт влажный','s':'Отложить до завтра','f':'Подкормил','o':'Действие закончилось'}
    def button(a):
        return {'text':labels[a],'callback_data':f'{a}:{rid}'}
    rows=[]
    if 'w' in actions and 'm' in actions:
        rows.append([button('w'),button('m')])
    else:
        rows.extend([[button(a)] for a in actions if a in ('w','m')])
    rows.extend([[button(a)] for a in actions if a not in ('w','m','s')])
    if 's' in actions:
        rows.append([button('s')])
    return rows

def send_task(plant,key,day,actions,text,send,feed=None,presentation=None,preview_url=None):
    rid=reserve(plant,key,day,actions,feed,presentation)
    if not rid:
        return False
    buttons=make_buttons(actions,rid)
    ok = send(text,buttons,plant,preview_url=preview_url) if preview_url is not None else send(text,buttons,plant)
    if not ok:
        release(rid)
        raise RuntimeError('Telegram delivery failed')
    return True
