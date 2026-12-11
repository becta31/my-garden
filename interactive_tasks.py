from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from send_tasks import (load_plants, load_history, load_feed_history, get_weather,
    load_last_temp, build_weather_line, build_ai_prompt, weather_comment_fallback,
    get_ai_comment, md_escape, days_since_last_reminder, watering_interval,
    parse_iso_dt, send_to_telegram)
from rules import get_feed_due_status
from interactive import read_state, effective_history, due_override, send_task, mutate

def main():
    plants=load_plants()
    if not plants:
        raise RuntimeError('No plants')
    now=datetime.now(timezone.utc)
    local=now.astimezone(ZoneInfo('Europe/Moscow'))
    today=local.date().isoformat()
    state,_=read_state()
    history,feeds=effective_history(load_history(),load_feed_history(),state)
    tasks=[]
    water_ids=[]
    feed_ids=[]
    for p in plants:
        pid=p['id']
        key='water:'+pid
        if due_override(state,key,today,days_since_last_reminder(pid,history,now)>=watering_interval(p,local.month)):
            water_ids.append(pid)
            tasks.append((pid,key,['w','m','s'],p['name']+' — '+p['waterCheck'],None))
        blocked=p.get('feedBlockedUntil')
        osmokey='osmo:'+pid
        reviewed=any(t.get('key')==osmokey and t.get('result')=='o' and t['day']>=blocked for t in state['reminders'].values()) if blocked else False
        if blocked and today>=blocked and not reviewed and due_override(state,osmokey,today,True):
            tasks.append((pid,osmokey,['o','s'],p['name']+' — проверить остаточное действие Osmocote Bloom. Не вносить удобрение автоматически.',None))
        if blocked and (today<=blocked or not reviewed):
            continue
        for f in p.get('feeds',[]):
            fid=f['id']
            key='feed:'+pid+':'+fid
            status=get_feed_due_status(p,f,feeds,now,parse_iso_dt)
            # A deferral cannot override stage/season/feeding safety restrictions.
            if status['due'] and due_override(state,key,today,True):
                feed_ids.append((pid,fid))
                tasks.append((pid,key,['f','s'],p['name']+' — '+status['message'],fid))
    weather=get_weather()
    prev=state.get('weather',{}).get('temp',load_last_temp())
    temp=weather.get('temp')
    delta=temp-prev if temp is not None and prev is not None else None
    comment=get_ai_comment(build_ai_prompt(weather,local.month,delta,plants,water_ids,feed_ids)) or weather_comment_fallback(weather,local.month,delta)
    if temp is not None:
        def update_weather(s):
            s['weather']={'temp':temp,'saved_at':now.isoformat()}
            return True
        mutate(update_weather)
    if tasks:
        header='🌿 *План сада — '+md_escape(local.strftime('%d.%m'))+'*\n'+build_weather_line(weather)
        if comment:
            header+='\n'+md_escape(comment)
        send_to_telegram(header)
    else:
        header='🌿 '+md_escape('Сегодня проверок и подкормок нет.')+'\n'+build_weather_line(weather)
        if comment:
            header+='\n'+md_escape(comment)
        send_to_telegram(header)
    for pid,key,actions,text,feed in tasks:
        send_task(pid,key,today,actions,md_escape(text),send_to_telegram,feed)
    print(f'{len(tasks)} planned tasks')
if __name__=='__main__':
    main()
