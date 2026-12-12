import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from send_tasks import (get_last_event_ts, load_plants, load_history, load_feed_history, get_weather,
    load_last_temp, build_weather_line, build_ai_prompt, weather_comment_fallback,
    get_ai_comment, md_escape, days_since_last_reminder, watering_interval,
    parse_iso_dt)
from rules import get_feed_due_status
from interactive import read_state, effective_history, due_override, mutate
from scheduler import Broadcast, delivery_day
from check_interactive import active
from notification_format import next_water_check, season_title, card_description, card_preview_url

def main():
    now=datetime.now(timezone.utc)
    today=delivery_day(now)
    if today is None or os.environ.get('SCHEDULE_DAY', today) != today:
        print('Skipped automatic run outside its Moscow delivery window')
        return
    state,_=read_state()
    if state.get('broadcasts',{}).get(today,{}).get('complete'):
        print('Daily broadcast already complete')
        return
    if not active():
        raise RuntimeError('Interactive webhook is required for scheduled delivery')
    plants=load_plants()
    if not plants:
        raise RuntimeError('No plants')
    local=now.astimezone(ZoneInfo('Europe/Moscow'))
    history,feeds=effective_history(load_history(),load_feed_history(),state)
    tasks=[]
    water_ids=[]
    feed_ids=[]
    water_tasks=[]
    for p in plants:
        pid=p['id']
        key='water:'+pid
        if due_override(state,key,today,days_since_last_reminder(pid,history,now)>=watering_interval(p,local.month)):
            water_ids.append(pid)
            water_tasks.append((p,key))
        blocked=p.get('feedBlockedUntil')
        osmokey='osmo:'+pid
        reviewed=any(t.get('key')==osmokey and t.get('result')=='o' and t['day']>=blocked for t in state['reminders'].values()) if blocked else False
        if blocked and today>=blocked and not reviewed and due_override(state,osmokey,today,True):
            last=parse_iso_dt(get_last_event_ts(history.get(pid,{})))
            last_day=last.astimezone(ZoneInfo('Europe/Moscow')).date().isoformat() if last else today
            water_date=state['deferrals'].get('water:'+pid) or next_water_check(p,last_day)
            if pid in water_ids or water_date<=today:
                water_date=next_water_check(p,today)
            osmo_desc=card_description('🧪 Проверить остаточное действие Osmocote Bloom. Не вносить удобрение автоматически.')
            osmo_url=card_preview_url(pid,season_title(local.month,'Osmocote'),osmo_desc,cache_key=today)
            tasks.append((pid,osmokey,['o','s'],'🧪 Проверка Osmocote',None,{'nextCheck':water_date},osmo_url))
        if blocked and (today<=blocked or not reviewed):
            continue
        for f in p.get('feeds',[]):
            fid=f['id']
            key='feed:'+pid+':'+fid
            status=get_feed_due_status(p,f,feeds,now,parse_iso_dt)
            # A deferral cannot override stage/season/feeding safety restrictions.
            if status['due'] and due_override(state,key,today,True):
                feed_ids.append((pid,fid))
                feed_desc=card_description('🧪 '+status['message'])
                feed_url=card_preview_url(pid,season_title(local.month,'Подкормка'),feed_desc,cache_key=today)
                tasks.append((pid,key,['f','s'],'🧪 Подкормка',fid,{'feedInterval':int(f.get('intervalDays',999)),'feedMonths':f.get('months') or []},feed_url))
    # Water and feeding buttons remain separate, so confirming one cannot mark the other.
    water_cards=[]
    for p,key in water_tasks:
        pid=p['id']
        if any(plant_id==pid for plant_id,_ in feed_ids):
            info='🧪 Подкормка: назначена отдельной карточкой'
        elif p.get('feedBlockedUntil') and today<=p['feedBlockedUntil']:
            info='🧪 Osmocote: до '+p['feedBlockedUntil']
        elif p.get('feedBlockedUntil') and any(t[1]=='osmo:'+pid for t in tasks):
            info='🧪 Osmocote: проверить действие'
        else:
            info='🧪 Подкормка: не назначена'
        watering=p.get('watering',{})
        amount=watering.get('volumeMl')
        pots=watering.get('potVolumesMl')
        volume=p.get('soilVolumeLiters')
        detail=''
        if volume is not None:
            detail='\nГрунт: '+(' + '.join(str(v) for v in pots) if pots else str(round(volume*1000)))+' мл.'
        if amount:
            detail+='\nПри необходимости: ориентир '+str(amount['min'])+'–'+str(amount['max'])+' мл'+(' на горшок' if pots else '')+'. Поливать постепенно, учитывать фактическое увлажнение.'
        elif watering.get('volumeMode')=='flush':
            detail+='\nПролить субстрат при необходимости, дать воде стечь.'
        elif watering.get('volumeMode')=='dormant':
            detail+='\nВ покое фиксированный объём не назначается.'
        water_desc=card_description('💧 '+p['waterCheck']+detail,info)
        water_url=card_preview_url(pid,season_title(local.month),water_desc,cache_key=today)
        water_cards.append((pid,key,['w','m','s'],'💧 Полив и проверка грунта',None,{'nextCheck':next_water_check(p,today)},water_url))
    plant_order={p['id']:idx for idx,p in enumerate(plants)}
    tasks=sorted(water_cards+tasks,key=lambda task:plant_order[task[0]])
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
    else:
        header='🌿 '+md_escape('Сегодня проверок и подкормок нет.')+'\n'+build_weather_line(weather)
        if comment:
            header+='\n'+md_escape(comment)
    Broadcast(today).deliver(header,tasks)
    print(f'{len(tasks)} planned tasks')
if __name__=='__main__':
    main()
