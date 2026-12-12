import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import handler,{applyEvent,PLANT_NAMES,renderCardHtml,nextCheck,confirmationText,confirmationPayload} from '../worker.mjs';
const now=new Date('2026-12-11T22:00:00Z');
const id='a'.repeat(24);
function fixture(actions=['w','m','s']){
 return {reminders:{[id]:{plant:'test',key:'water:test',day:'2026-12-12',actions,feed:'food'}},waterings:[],feedings:[],deferrals:{}};
}
test('watering and duplicate',()=>{let s=fixture();assert.equal(applyEvent(s,'w:'+id,now),'Полив записан');assert.equal(applyEvent(s,'w:'+id,now),'Уже обработано');assert.equal(s.waterings.length,1);assert.equal(s.feedings.length,0)});
test('wet and tomorrow Moscow',()=>{let s=fixture();applyEvent(s,'m:'+id,now);assert.equal(s.deferrals['water:test'],'2026-12-13');assert.equal(s.waterings.length,0)});
test('snooze no facts',()=>{let s=fixture();applyEvent(s,'s:'+id,now);assert.equal(s.deferrals['water:test'],'2026-12-13');assert.equal(s.waterings.length+s.feedings.length,0)});
test('feeding separate',()=>{let s=fixture(['f','s']);applyEvent(s,'f:'+id,now);assert.equal(s.feedings.length,1);assert.equal(s.waterings.length,0)});
test('invalid action and stale',()=>{let s=fixture();assert.equal(applyEvent(s,'f:'+id,now),'Недействительное напоминание');assert.equal(applyEvent(s,'w:'+id,new Date('2026-12-13T10:00Z')),'Напоминание устарело');assert.equal(s.waterings.length,0)});
test('secret required',async()=>{const r=await handler.fetch(new Request('https://example.org/telegram',{method:'POST',body:'{}'}),{WEBHOOK_SECRET:'secret'});assert.equal(r.status,403)});
test('wrong chat denied',async()=>{const r=await handler.fetch(new Request('https://example.org/telegram',{method:'POST',headers:{'X-Telegram-Bot-Api-Secret-Token':'secret'},body:JSON.stringify({callback_query:{from:{id:2},message:{chat:{id:2}}}})}),{WEBHOOK_SECRET:'secret',TELEGRAM_CHAT_ID:'1'});assert.equal(r.status,403)});
test('osmocote review is not a feeding',()=>{let s=fixture(['o','s']);applyEvent(s,'o:'+id,now);assert.equal(s.feedings.length,0)});
test('GitHub CAS conflict retries against fresh snapshot; duplicate no additional write',async()=>{
 const original=globalThis.fetch;
 let state=fixture(), writes=0, reads=0;
 const env={WEBHOOK_SECRET:'secret',TELEGRAM_CHAT_ID:'1',GITHUB_TOKEN:'dummy',TELEGRAM_TOKEN:'dummy'};
 const today=new Date(Date.now()+10800000).toISOString().slice(0,10);
 state.reminders[id].day=today;
 const req=()=>new Request('https://example.org/telegram',{method:'POST',headers:{'X-Telegram-Bot-Api-Secret-Token':'secret'},body:JSON.stringify({callback_query:{id:'test',from:{id:1},message:{chat:{id:1},message_id:2},data:'w:'+id}})});
 globalThis.fetch=async(url,opts={})=>{
  if(url.startsWith('https://api.telegram.org'))return Response.json({ok:true});
  if(opts.method==='PUT'){
   writes++;
   if(writes===1){state.weather={temp:5};return new Response('',{status:409});}
   const incoming=JSON.parse(opts.body);
   assert.equal(incoming.sha,'sha2');
   state=JSON.parse(Buffer.from(incoming.content,'base64').toString('utf8'));
   return Response.json({ok:true});
  }
  reads++;
  return Response.json({sha:'sha'+reads,content:Buffer.from(JSON.stringify(state)).toString('base64')});
 };
 try{
  assert.equal((await handler.fetch(req(),env)).status,200);
  assert.equal(state.waterings.length,1);
  assert.equal(state.weather.temp,5);
  assert.equal((await handler.fetch(req(),env)).status,200);
  assert.equal(state.waterings.length,1);
  assert.equal(writes,2);
 }finally{globalThis.fetch=original;}
});

test('status displays next watering check and does not duplicate suffix',()=>{
 const task={result:'w',resultAt:'2026-12-12T09:00:00Z',presentation:{nextCheck:'2026-12-15'}};
 const status=confirmationText(task);
 assert.match(status,/15\.12\.2026/);
 const message={chat:{id:1},message_id:2,caption:'Фиалки\n💧 Проверить грунт',caption_entities:[{type:'bold',offset:0,length:6}]};
 let edit=confirmationPayload(message,status);
 assert.equal(edit.method,'editMessageCaption');
 assert.deepEqual(edit.body.reply_markup,{inline_keyboard:[]});
 assert.deepEqual(edit.body.caption_entities,message.caption_entities);
 assert.equal(confirmationPayload({...message,caption:edit.body.caption},status).body.caption,edit.body.caption);
});
test('text card confirmation preserves link_preview_options',()=>{
 const preview={url:'https://my-garden-bot.becta31.workers.dev/card?p=violets',prefer_small_media:true,show_above_text:true};
 const message={chat:{id:1},message_id:2,text:'💧 Полив и проверка грунта',link_preview_options:preview};
 const status=confirmationText({result:'w',resultAt:'2026-12-12T09:00:00Z',presentation:{nextCheck:'2026-12-15'}});
 const edit=confirmationPayload(message,status);
 assert.equal(edit.method,'editMessageText');
 assert.deepEqual(edit.body.link_preview_options,preview);
 assert.match(edit.body.text,/Полив записан/);
 assert.equal(confirmationPayload({...message,text:edit.body.text},status).body.text,edit.body.text);
});
test('feeding next eligible scheduled date uses full elapsed days and season',()=>{
 assert.equal(nextCheck({result:'f',resultAt:'2026-12-12T09:00:00Z',presentation:{feedInterval:30,feedMonths:[1]}}),'2027-01-12');
 assert.equal(nextCheck({result:'f',resultAt:'2026-12-12T07:00:00Z',presentation:{feedInterval:30,feedMonths:[3]}}),'2027-03-01');
});
test('wet/snooze next day Moscow',()=>{
 assert.equal(nextCheck({result:'m',resultAt:'2026-12-12T22:00:00Z'}),'2026-12-14');
 assert.equal(nextCheck({result:'s',resultAt:'2026-12-12T20:30:00Z'}),'2026-12-13');
});
test('smoke ID edits text link-preview path without touching GitHub history',async()=>{
 const original=globalThis.fetch,calls=[];
 const preview={url:'https://my-garden-bot.becta31.workers.dev/card?p=violets',prefer_small_media:true,show_above_text:true};
 globalThis.fetch=async(url,opts)=>{
  calls.push({url,body:JSON.parse(opts.body)});
  assert.ok(url.startsWith('https://api.telegram.org/'));
  return Response.json({ok:true});
 };
 try{
  const r=await handler.fetch(new Request('https://example.org/telegram',{method:'POST',headers:{'X-Telegram-Bot-Api-Secret-Token':'secret'},body:JSON.stringify({callback_query:{id:'test',from:{id:1},message:{chat:{id:1},message_id:2,text:'🧪 ТЕСТ · оформление, без записи ухода',link_preview_options:preview},data:'s:'+'0'.repeat(24)}})}),{WEBHOOK_SECRET:'secret',TELEGRAM_CHAT_ID:'1',TELEGRAM_TOKEN:'dummy',GITHUB_TOKEN:'unused'});
  assert.equal(r.status,200);
  assert.equal(await r.text(),'Test OK');
  assert.match(calls[1].url,/editMessageText$/);
  assert.match(calls[1].body.text,/без записи/);
  assert.deepEqual(calls[1].body.link_preview_options,preview);
 }finally{globalThis.fetch=original;}
});
test('card endpoint renders OpenGraph tags for all 14 plant groups and escapes HTML',async()=>{
 const plants=JSON.parse(fs.readFileSync(new URL('../plants.json',import.meta.url),'utf8')).plants;
 assert.equal(plants.length,14);
 assert.equal(Object.keys(PLANT_NAMES).length,14);
 for(const plant of plants){
  assert.equal(PLANT_NAMES[plant.id],plant.name);
  const res=await handler.fetch(new Request(`https://my-garden-bot.becta31.workers.dev/card?p=${plant.id}&t=${encodeURIComponent('Зимний режим')}&d=${encodeURIComponent('💧 '+plant.waterCheck)}`),{});
  assert.equal(res.status,200);
  const html=await res.text();
  assert.match(html,new RegExp(`property="og:site_name" content="[^"]*`));
  assert.ok(html.includes(`assets/cards/${plant.id}.jpg`));
  assert.ok(html.includes('<meta name="twitter:card" content="summary">'));
 }
 const missing=await handler.fetch(new Request('https://my-garden-bot.becta31.workers.dev/card?p=unknown'),{});
 assert.equal(missing.status,404);
 const escaped=renderCardHtml('https://example.org/card?p=violets&t=%3Cscript%3E&d=a%26b');
 assert.ok(!escaped.includes('<script>'));
 assert.ok(escaped.includes('&lt;script&gt;'));
 assert.ok(escaped.includes('a&amp;b'));
});

test('scheduled slots map to Moscow day and reject late events', async () => {
  const { scheduleDay } = await import('../worker.mjs');
  const times = suffix => new Date('2026-12-12T'+suffix+'Z');
  assert.equal(scheduleDay(+times('08:00:00'), times('08:00:00')), '2026-12-12');
  assert.equal(scheduleDay(+times('08:12:00'), times('08:14:59')), '2026-12-12');
  assert.equal(scheduleDay(+times('08:00:00'), times('08:15:00')), null);
  assert.equal(scheduleDay(+times('08:01:00'), times('08:01:00')), null);
  assert.equal(scheduleDay(Date.parse('2026-12-11T08:12:00Z'), times('08:00:00')), null);
});

test('probe requires the shared secret and only dispatches the test workflow', async () => {
  const { default: worker } = await import('../worker.mjs');
  const env = { WEBHOOK_SECRET: 'test-secret', GITHUB_TOKEN: 'test-token' };
  const makeProbe = headers => new Request('https://example.test/internal/schedule-probe', {method: 'POST', headers});
  assert.equal((await worker.fetch(makeProbe({}), env)).status, 403);
  const original = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    assert.match(url, /\/repos\/becta31\/my-garden\/dispatches$/);
    assert.deepEqual(JSON.parse(init.body), { event_type: 'garden-reminder-probe', client_payload: {} });
    return new Response(null, {status: 204});
  };
  try {
    assert.equal((await worker.fetch(makeProbe({'X-Telegram-Bot-Api-Secret-Token': 'test-secret'}), env)).status, 204);
  } finally {
    globalThis.fetch = original;
  }
});

test('scheduled handler dispatches only valid production slots', async t => {
  const { default: worker } = await import('../worker.mjs');
  t.mock.timers.enable({apis: ['Date'], now: new Date('2026-12-12T08:03:00Z')});
  const outgoing = t.mock.method(globalThis, 'fetch', async (_url, init) => {
    assert.deepEqual(JSON.parse(init.body), {
      event_type: 'garden-reminder-cron',
      client_payload: { day: '2026-12-12' },
    });
    return new Response(null, {status: 204});
  });
  const env = { GITHUB_TOKEN: 'test-token' };
  const cron = '0,3,6,9,12 8 * * *';
  const scheduledTime = Date.now();
  await worker.scheduled({cron, scheduledTime}, env);
  await worker.scheduled({cron: '* * * * *', scheduledTime}, env);
  t.mock.timers.setTime(Date.parse('2026-12-12T08:15:00Z'));
  await worker.scheduled({cron, scheduledTime}, env);
  assert.equal(outgoing.mock.callCount(), 1);
});
