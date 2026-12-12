import { test } from 'node:test';
import assert from 'node:assert/strict';
import { apply, parseStepLimit, POLICY_MARKER, STOP_REASON } from '../dsh-plugin/runtime-policy.mjs';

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
