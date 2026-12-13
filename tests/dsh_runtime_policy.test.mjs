import { test } from 'node:test';
import assert from 'node:assert/strict';
import { apply, parseStepLimit, POLICY_MARKER, STOP_REASON, REPAIR_SOURCE } from '../dsh-plugin/runtime-policy.mjs';

function setup(limit) {
  const prior = process.env.LEX_NATIVE_MAX_STEPS;
  process.env.LEX_NATIVE_MAX_STEPS = String(limit);
  const sections = [], contexts = [], handlers = {};
  try { apply({systemPrompt:{section:s=>sections.push(s),context:c=>contexts.push(c)}, on:(key, fn)=>{handlers[key]=fn;}}); }
  finally { if(prior===undefined) delete process.env.LEX_NATIVE_MAX_STEPS; else process.env.LEX_NATIVE_MAX_STEPS=prior; }
  const signal = new AbortController().signal;
  const cancellations=[];
  const agent={cancel:(...args)=>cancellations.push(args)};
  return {sections, contexts, handlers, hook:handlers['agent/pre-step'], signal, agent, cancellations};
}

test('strict limits, no accidental unbounded policy',()=>{
  for(const s of ['0','1','24','64']) assert.equal(parseStepLimit(s),Number(s));
  for(const s of ['', '-1','65','01','1.0','NaN',' 2',undefined,2]) assert.throws(()=>parseStepLimit(s));
});
test('native system prompt guidance and no added tool registrations',()=>{
  const f=setup(2); assert.equal(f.sections.length,1);assert.ok(f.sections[0].text.includes(POLICY_MARKER));assert.ok(f.sections[0].text.includes('At most 2'));
});
test('preserve downstream decision and cancel at next proposed step',async()=>{
  const f=setup(2);const decision={kind:'enter',messages:[{id:'original'}],startsRequestSeries:true};let count=0;
  const next=async()=>{count++;return decision;};
  for(const step of [1,2])assert.equal(await f.hook({...f,step},next),decision);
  assert.deepEqual(await f.hook({...f,step:3},next),{kind:'reject'});
  assert.equal(count,2);assert.deepEqual(f.cancellations,[[{kind:'hook',reason:STOP_REASON},{keepInbox:true}]]);
});
test('zero disables limit; independent agents and new turns use native coordinates',async()=>{
  const off=setup(0); assert.equal(await off.hook({...off,step:100},async()=>7),7);
  const on=setup(1);for(const turn of [1,2])assert.equal(await on.hook({...on,turn,step:1},async()=>turn),turn);
  assert.equal(on.cancellations.length,0);
});
test('abort is respected before downstream hook; invalid coordinates fail',async()=>{
  const f=setup(2);const ac=new AbortController();ac.abort(new Error('cancelled'));let called=false;
  const next=async()=>{called=true;}; await assert.rejects(f.hook({...f,step:1,signal:ac.signal},next),/cancelled/);
  await assert.rejects(f.hook({...f,step:0},next),/Invalid native step/);assert.equal(called,false);
});

function repairFixture(limit=24, enabled='1'){
  const old=process.env.LEX_NATIVE_AUTO_REPAIR;process.env.LEX_NATIVE_AUTO_REPAIR=enabled;
  let f;try{f=setup(limit);}finally{if(old===undefined)delete process.env.LEX_NATIVE_AUTO_REPAIR;else process.env.LEX_NATIVE_AUTO_REPAIR=old;}
  const session={},messages=[];Object.assign(f.agent,{session,inbox:{nextStep:[],nextTurn:[]},steer:m=>messages.push(m)});
  const emit=(type,data)=>f.handlers['session/event'](session,{type,data});
  const plan={version:1,status:'needs_revision',stage:3,nodes:[['scope','confirm_authorized_scope','done'],['retrieval','retrieve_sources','done'],['reasoning','decompose_and_reason','done'],['draft','compose_draft','done'],['audit','run_program_audit','done'],['complete_draft','complete_draft','auto_action'],['revise','revise_draft','ready'],['reaudit','rerun_program_audit','pending'],['human_review','human_review','required']].map(([id,action,state])=>({id,action,state,issue_count:0})),edges:[['scope','retrieval'],['retrieval','reasoning'],['reasoning','draft'],['draft','audit'],['audit','complete_draft'],['complete_draft','revise'],['revise','reaudit'],['reaudit','human_review']],next_actions:['complete_draft','revise_draft','rerun_program_audit'],auto_actions:['complete_draft'],manual_actions:[],issue_count:1,issue_truncated:false,unknown_issue_count:0,evidence_count:1,section_count:1,proof_nodes:[],proof_edges:[],proof_unbound:0,human_review_required:true};
  emit('turn/start',{turn:1});emit('tool/call',{turn:1,step:1,name:'lex_submit_draft',callId:'id'});
  emit('tool/result',{turn:1,step:1,message:{role:'tool',toolCallId:'id',content:[{type:'text',text:JSON.stringify({task_id:'private-task',state:'unverified',sections:{analysis:'分析'},evidence:[{text:'private-source'}],issues:[{code:'empty_draft'}],plan})}]}});
  emit('step/end',{turn:1,step:1});emit('assistant/message',{turn:1,step:2,stream:[{type:'chunk',chunk:{type:'finish',reason:{kind:'stop'}}}]});emit('step/end',{turn:1,step:2});
  return {...f,messages,stop:()=>f.handlers['agent/turn-stopping']?.({agent:f.agent,turn:1,signal:f.signal})};
}
test('native stop hook schedules exactly one identified non-human continuation, without source text',()=>{
  const f=repairFixture();f.stop();f.stop();assert.equal(f.messages.length,1);
  const m=f.messages[0];assert.equal(m.role,'user');assert.equal(m.source.kind,REPAIR_SOURCE);assert.match(m.id,/^[a-f0-9-]{36}$/);
  assert.match(m.content[0].text,/empty_draft/);assert.match(m.content[0].text,/complete_draft/);assert.doesNotMatch(m.content[0].text,/private-task|private-source/);
});
test('queued work, opt-out and budget take precedence over auto-repair',()=>{
  for(const key of ['nextStep','nextTurn']){const f=repairFixture();f.agent.inbox[key].push({});f.stop();assert.equal(f.messages.length,0);}
  for(const f of [repairFixture(4),repairFixture(24,'0')]){f.stop();assert.equal(f.messages.length,0);}
});
