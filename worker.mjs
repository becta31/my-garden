// Telegram callback handler. GitHub Contents API compare-and-swap is the transaction boundary.
const base = 'https://api.github.com/repos/becta31/my-garden/contents/garden_events.json';
const moscowDay = d => new Date(+d + 10800000).toISOString().slice(0,10);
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
  return {w:'Полив записан',f:'Подкормка записана',m:'Грунт влажный. Проверка завтра',s:'Отложено до завтра',o:'Проверка зафиксирована'}[action];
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
    if(result==='Уже обработано'||result==='Недействительное напоминание'||result==='Напоминание устарело') return result;
    const wr=await fetch(base,{method:'PUT',headers,body:JSON.stringify({message:'Garden: confirmed callback',sha:obj.sha,branch:'main',content:encode(state)})});
    if(wr.ok) return result;
    if(![409,422].includes(wr.status)) throw Error('GitHub write '+wr.status);
  }
  throw Error('GitHub conflict retry exhausted');
}
async function telegram(env,method,body){
  const r=await fetch('https://api.telegram.org/bot'+env.TELEGRAM_TOKEN+'/'+method,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)});
  if(!r.ok || !(await r.json()).ok) throw Error('Telegram request failed');
}
export default {async fetch(request,env){
  const path=new URL(request.url).pathname;
  if(path==='/health') return Response.json({version:1,configured:Boolean(env.TELEGRAM_TOKEN&&env.TELEGRAM_CHAT_ID&&env.GITHUB_TOKEN&&env.WEBHOOK_SECRET)});
  if(path!=='/telegram' || request.method!=='POST') return new Response('Not found',{status:404});
  if(!env.WEBHOOK_SECRET || request.headers.get('X-Telegram-Bot-Api-Secret-Token')!==env.WEBHOOK_SECRET) return new Response('Forbidden',{status:403});
  try{
    const u=await request.json(), q=u.callback_query;
    if(!q) return new Response('OK');
    if(String(q.message?.chat?.id)!==String(env.TELEGRAM_CHAT_ID)||String(q.from?.id)!==String(env.TELEGRAM_CHAT_ID)) return new Response('Forbidden',{status:403});
    if(!/^[wfmso]:[a-f0-9]{24}$/.test(q.data||'')) return new Response('Bad callback',{status:400});
    const result=await commit(env,q.data);
    try {await telegram(env,'answerCallbackQuery',{callback_query_id:q.id,text:result});} catch {}
    try {await telegram(env,'editMessageReplyMarkup',{chat_id:q.message.chat.id,message_id:q.message.message_id,reply_markup:{inline_keyboard:[]}});} catch {}
    return new Response('OK');
  }catch {return new Response('Retry',{status:503});}
}};
