// Telegram callback handler + dynamic link-preview card renderer.
// GitHub Contents API compare-and-swap is the transaction boundary.
const base = 'https://api.github.com/repos/becta31/my-garden/contents/garden_events.json';
const moscowDay = d => new Date(+d + 10800000).toISOString().slice(0,10);
const tomorrowMoscow = d => moscowDay(new Date(+d + 86400000));
const formatDay = d => d.split('-').reverse().join('.');
const statuses = {w:'Полив записан',f:'Подкормка записана',m:'Грунт влажный. Проверка завтра',s:'Отложено до завтра',o:'Проверка зафиксирована'};
const TEST_ID = '0'.repeat(24);

export const PLANT_NAMES = {
  'citrus-group': 'Лимоны / Цитрусы',
  'adenium-young': 'Адениум (Молодой)',
  'cactus-seeds': 'Кактусы',
  'pomegranate-mini': 'Гранат комнатный',
  'violets': 'Фиалки',
  'orchid-ok': 'Орхидея',
  'gloxinia': 'Глоксиния',
  'zamioculcas': 'Замиокулькас',
  'nolina': 'Нолина (Бокарнея)',
  'aloe': 'Алоэ вера',
  'anacampseros': 'Анакампсерос',
  'echeveria': 'Эхеверии (2 горшка)',
  'haworthia': 'Хавортия',
  'faucaria': 'Фаукария',
};

const escHtml = s => String(s ?? '')
  .replace(/&/g, '&amp;')
  .replace(/</g, '&lt;')
  .replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;')
  .replace(/'/g, '&#39;');

const escAttr = s => escHtml(s).replace(/\r?\n/g, '&#10;');

export function renderCardHtml(url) {
  const u = new URL(url);
  const plantId = (u.searchParams.get('p') || '').trim();
  const plantName = PLANT_NAMES[plantId];
  if (!plantName) return null;
  const title = (u.searchParams.get('t') || 'Уход за растением').slice(0, 120);
  const description = (u.searchParams.get('d') || '').slice(0, 700);
  const imageUrl = `https://raw.githubusercontent.com/becta31/my-garden/main/assets/cards/${encodeURIComponent(plantId)}.jpg`;
  const pageUrl = u.toString();
  const paragraphs = description
    .split(/\r?\n/)
    .filter(Boolean)
    .map(line => `<p>${escHtml(line)}</p>`)
    .join('');
  return `<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${escHtml(plantName)}</title>
<meta name="description" content="${escAttr(description)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="${escAttr(plantName)}">
<meta name="application-name" content="${escAttr(plantName)}">
<meta property="og:title" content="${escAttr(title)}">
<meta property="og:description" content="${escAttr(description)}">
<meta property="og:url" content="${escAttr(pageUrl)}">
<meta property="og:image" content="${escAttr(imageUrl)}">
<meta property="og:image:type" content="image/jpeg">
<meta property="og:image:width" content="256">
<meta property="og:image:height" content="256">
<meta name="twitter:card" content="summary">
<meta name="twitter:title" content="${escAttr(title)}">
<meta name="twitter:description" content="${escAttr(description)}">
<meta name="twitter:image" content="${escAttr(imageUrl)}">
<style>
:root{color-scheme:light dark}body{font:16px system-ui;margin:20px;max-width:540px}article{display:flex;gap:12px;align-items:flex-start}img{width:64px;height:64px;border-radius:12px;object-fit:cover}h1{font-size:20px;margin:0 0 4px}p{margin:6px 0}.sub{color:gray}
</style>
</head>
<body><article><img src="${escAttr(imageUrl)}" width="64" height="64" alt="${escAttr(plantName)}"><section><h1>${escHtml(plantName)}</h1><p class="sub">${escHtml(title)}</p>${paragraphs}</section></article></body>
</html>`;
}

export function nextCheck(task) {
  const at = new Date(task.resultAt);
  if (task.result==='m'||task.result==='s') return tomorrowMoscow(at);
  if (task.result==='f' && Number.isInteger(task.presentation?.feedInterval)) {
    // The scheduler evaluates the elapsed full 24h intervals at 08:00 UTC.
    const threshold = +at + task.presentation.feedInterval * 86400000;
    const first = new Date(threshold);
    let d = new Date(first.toISOString().slice(0,10)+'T08:00:00Z');
    if (+d < threshold) d = new Date(+d + 86400000);
    const months=task.presentation.feedMonths||[];
    for (let i=0; i<366; i++, d=new Date(+d+86400000)){
      if (!months.length||months.includes(d.getUTCMonth()+1)) return moscowDay(d);
    }
  }
  return task.presentation?.nextCheck || null;
}
export function confirmationText(task) {
  const day=nextCheck(task);
  const label=task.result==='f'?'Следующая проверка подкормки (если условия подходят)':task.result==='o'?'Следующая проверка полива (по плану)':'Следующая проверка';
  return '✅ '+statuses[task.result]+(day?'\n📅 '+label+': '+formatDay(day)+' · 11:00 МСК':'\n📅 Следующая проверка — по графику');
}
export function confirmationPayload(message, status) {
  const caption=typeof message.caption==='string';
  const original=caption?message.caption:(message.text||'');
  const baseText=original.split('\n\n✅ ')[0];
  const sourceEntities=caption?message.caption_entities:message.entities;
  const entities=(sourceEntities||[]).filter(e=>e.offset+e.length<=baseText.length);
  const result={chat_id:message.chat.id,message_id:message.message_id,reply_markup:{inline_keyboard:[]}};
  if(caption) return {method:'editMessageCaption',body:{...result,caption:baseText+'\n\n'+status,caption_entities:entities}};
  const body={...result,text:baseText+'\n\n'+status,entities};
  if(message.link_preview_options) body.link_preview_options=message.link_preview_options;
  return {method:'editMessageText',body};
}
export function applyEvent(state, data, now = new Date()) {
  const [action,id] = data.split(':');
  const task = state.reminders[id];
  if (!task || !task.actions.includes(action)) return 'Недействительное напоминание';
  if (task.result) return 'Уже обработано';
  if (task.day !== moscowDay(now)) return 'Напоминание устарело';
  const ts = now.toISOString();
  task.result = action;
  task.resultAt = ts;
  if (action === 'w') state.waterings.push({id,plant:task.plant,at:ts});
  if (action === 'f') state.feedings.push({id,plant:task.plant,feed:task.feed,at:ts});
  if (action === 'm' || action === 's') {
    const tomorrow = moscowDay(new Date(+now + 86400000));
    state.deferrals[task.key] = tomorrow;
  } else delete state.deferrals[task.key];
  return statuses[action];
}
const decode = s => JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(s),c=>c.charCodeAt(0))));
const encode = s => btoa(Array.from(new TextEncoder().encode(JSON.stringify(s,null,2)),c=>String.fromCharCode(c)).join(''));
async function commit(env,data) {
  const headers = {Authorization:'Bearer '+env.GITHUB_TOKEN,Accept:'application/vnd.github+json','User-Agent':'garden-worker','Content-Type':'application/json'};
  for(let i=0;i<5;i++){
    const r=await fetch(base+'?ref=main',{headers});
    if(!r.ok) throw Error('GitHub read '+r.status);
    const obj=await r.json(), state=decode(obj.content);
    const result=applyEvent(state,data);
    const task=state.reminders[data.split(':')[1]];
    if(result==='Уже обработано'||result==='Недействительное напоминание'||result==='Напоминание устарело') return {result,task};
    const wr=await fetch(base,{method:'PUT',headers,body:JSON.stringify({message:'Garden: confirmed callback',sha:obj.sha,branch:'main',content:encode(state)})});
    if(wr.ok) return {result,task};
    if(![409,422].includes(wr.status)) throw Error('GitHub write '+wr.status);
  }
  throw Error('GitHub conflict retry exhausted');
}
async function telegram(env,method,body){
  const r=await fetch('https://api.telegram.org/bot'+env.TELEGRAM_TOKEN+'/'+method,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)});
  const data=await r.json();
  if(!r.ok || !data.ok) throw Error(data.description==='Bad Request: message is not modified'?'message is not modified':'Telegram request failed');
}
const reminderCron = '0,3,6,9,12 8 * * *';
const dispatchEndpoint = 'https://api.github.com/repos/becta31/my-garden/dispatches';

export function scheduleDay(scheduledTime, now) {
  const planned = new Date(scheduledTime);
  const day = moscowDay(planned);
  if (planned.getUTCHours() !== 8 || ![0, 3, 6, 9, 12].includes(planned.getUTCMinutes())) return null;
  if (now.getUTCHours() !== 8 || now.getUTCMinutes() >= 15 || moscowDay(now) !== day || +now < scheduledTime) return null;
  return day;
}

async function dispatchReminder(env, event, payload) {
  const response = await fetch(dispatchEndpoint, {
    method: 'POST',
    headers: {
      Authorization: 'Bearer '+env.GITHUB_TOKEN,
      Accept: 'application/vnd.github+json',
      'Content-Type': 'application/json',
      'User-Agent': 'garden-worker',
    },
    body: JSON.stringify({event_type: event, client_payload: payload}),
  });
  if (response.status !== 204) throw Error('GitHub dispatch HTTP '+response.status);
}

export default {
async scheduled(controller, env) {
  if (controller.cron !== reminderCron) return;
  const day = scheduleDay(controller.scheduledTime, new Date());
  if (day) await dispatchReminder(env, 'garden-reminder-cron', {day});
},
async fetch(request,env){
  const path=new URL(request.url).pathname;
  if(path==='/health') return Response.json({version:1,configured:Boolean(env.TELEGRAM_TOKEN&&env.TELEGRAM_CHAT_ID&&env.GITHUB_TOKEN&&env.WEBHOOK_SECRET)});
  if(path==='/card' && (request.method==='GET'||request.method==='HEAD')){
    const html=renderCardHtml(request.url);
    if(!html) return new Response('Not found',{status:404});
    return new Response(request.method==='HEAD'?null:html,{status:200,headers:{'content-type':'text/html; charset=utf-8','cache-control':'public, max-age=300'}});
  }
  if(path==='/internal/schedule-probe' && request.method==='POST') {
    if(!env.WEBHOOK_SECRET || request.headers.get('X-Telegram-Bot-Api-Secret-Token')!==env.WEBHOOK_SECRET) return new Response('Forbidden',{status:403});
    try {
      await dispatchReminder(env, 'garden-reminder-probe', {});
      return new Response(null,{status:204});
    } catch (error) {
      console.error(String(error));
      return new Response('GitHub dispatch failed',{status:502});
    }
  }
  if(path!=='/telegram' || request.method!=='POST') return new Response('Not found',{status:404});
  if(!env.WEBHOOK_SECRET || request.headers.get('X-Telegram-Bot-Api-Secret-Token')!==env.WEBHOOK_SECRET) return new Response('Forbidden',{status:403});
  try{
    const u=await request.json(), q=u.callback_query;
    if(!q) return new Response('OK');
    if(String(q.message?.chat?.id)!==String(env.TELEGRAM_CHAT_ID)||String(q.from?.id)!==String(env.TELEGRAM_CHAT_ID)) return new Response('Forbidden',{status:403});
    if(!/^[wfmso]:[a-f0-9]{24}$/.test(q.data||'')) return new Response('Bad callback',{status:400});
    const [action,id]=q.data.split(':');
    // Reserved test ID cannot write care history. Only a clearly marked test message uses it.
    if (id===TEST_ID && (q.message.caption?.startsWith('🧪 ТЕСТ') || q.message.text?.startsWith('🧪 ТЕСТ'))) {
      const task={result:action,resultAt:new Date().toISOString(),presentation:{nextCheck:tomorrowMoscow(new Date()),feedInterval:30}};
      const status='✅ Тест: '+statuses[action]+' (без записи)\n📅 Следующая тестовая проверка: '+formatDay(nextCheck(task))+' · 11:00 МСК';
      try {await telegram(env,'answerCallbackQuery',{callback_query_id:q.id,text:'Тест без записи'});} catch {}
      const edit=confirmationPayload(q.message,status);
      await telegram(env,edit.method,edit.body);
      return new Response('Test OK');
    }
    const {result,task}=await commit(env,q.data);
    try {await telegram(env,'answerCallbackQuery',{callback_query_id:q.id,text:result});} catch {}
    if (task?.result && result!=='Недействительное напоминание' && result!=='Напоминание устарело') {
      const edit=confirmationPayload(q.message,confirmationText(task));
      // Retried callbacks after a completed edit must not duplicate the status.
      try {await telegram(env,edit.method,edit.body);} catch (e) {if (!e.message.includes('message is not modified')) throw e;}
    } else {
      try {await telegram(env,'editMessageReplyMarkup',{chat_id:q.message.chat.id,message_id:q.message.message_id,reply_markup:{inline_keyboard:[]}});} catch {}
    }
    return new Response('OK');
  }catch {return new Response('Retry',{status:503});}
}};
