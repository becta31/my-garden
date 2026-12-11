import {test} from 'node:test';
import assert from 'node:assert/strict';
import handler,{applyEvent} from '../worker.mjs';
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
