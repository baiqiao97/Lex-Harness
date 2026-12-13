import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createProjection, CONTEXT_MARKER} from '../dsh-plugin/runtime-context.mjs';
const event=(type,data)=>({type,data});
const start=(p,s,turn=1)=>p.observe(s,event('turn/start',{turn}));
function result(p,s,name,body,{turn=1,step=1,id='id',error=false}={}){
  p.observe(s,event('tool/call',{turn,step,name,callId:id}));
  p.observe(s,event('tool/result',{turn,step,message:{role:'tool',toolCallId:id,isError:error,content:[{type:'text',text:JSON.stringify(body)}]}}));
}
const task=(id,state='unverified',issues=[{code:'empty_draft'}])=>({task_id:id,state,evidence:[{text:'PRIVATE_EVIDENCE'}],issues});
test('latest real results and remaining step count are projected without raw text',()=>{
  const p=createProjection(),s={};start(p,s);
  assert.match(p.render(s,4),/completed_steps=0; remaining_before_next_request=4/);
  result(p,s,'lex_search',{scope:'explicit_source_ids',items:[{date_state:'historical',text:'PRIVATE_RAW'},{date_state:'effective'}]});
  result(p,s,'lex_start_task',task('secret-id'));
  p.observe(s,event('step/end',{turn:1,step:1}));
  const x=p.render(s,4);assert.ok(x.includes(CONTEXT_MARKER));assert.match(x,/remaining_before_next_request=3/);assert.match(x,/latest_search_hits=2; non_effective_or_unknown=1/);assert.match(x,/task_state=unverified; evidence_count=1; draft_issue_count=1; draft_issue_codes=empty_draft/);assert.doesNotMatch(x,/PRIVATE|secret-id/);
});
test('latest draft replaces stale audit for same task; other tasks are not merged',()=>{
  const p=createProjection(),s={};start(p,s);
  result(p,s,'lex_start_task',task('a'));result(p,s,'lex_submit_draft',task('a','awaiting_review',[]));
  assert.match(p.render(s,0),/task_state=awaiting_review; evidence_count=1; draft_issue_count=0/);assert.doesNotMatch(p.render(s,0),/empty_draft/);
  result(p,s,'lex_resume_task',task('b'));assert.match(p.render(s,0),/multiple_tasks=2/);assert.doesNotMatch(p.render(s,0),/task_state=/);
});
test('only paired current-turn results of known tools are recognized',()=>{
  const p=createProjection(),s={};start(p,s);
  const m={role:'tool',toolCallId:'unknown',content:[{type:'text',text:JSON.stringify(task('a'))}]};
  p.observe(s,event('tool/result',{turn:1,step:1,message:m}));
  result(p,s,'read',task('a'));result(p,s,'lex_start_task',task('a'),{turn:2});
  assert.doesNotMatch(p.render(s,24),/task_state=/);
  result(p,s,'lex_start_task',task('a'),{error:true});assert.match(p.render(s,24),/tool_failures_or_invalid_results=1/);assert.doesNotMatch(p.render(s,24),/task_state=/);
});
test('session and turn boundaries do not carry prior evidence into a new case',()=>{
  const p=createProjection(),a={},b={};start(p,a);result(p,a,'lex_start_task',task('a'));
  start(p,b);assert.doesNotMatch(p.render(b,3),/task_state=/);
  p.observe(a,event('turn/end',{turn:1}));assert.equal(p.render(a,3),'');start(p,a,2);assert.doesNotMatch(p.render(a,3),/task_state=/);
});
test('unrecognized codes and arbitrary model strings are never injected',()=>{
  const p=createProjection(),s={};start(p,s);result(p,s,'lex_check_citation',{status:'unverified',issues:['source_missing','{{ATTACK}}']});
  assert.match(p.render(s,1),/citation_issue_codes=source_missing; unknown_issue_codes=1/);assert.doesNotMatch(p.render(s,1),/ATTACK/);
  result(p,s,'lex_start_task',task('a','INJECT_ME'));assert.match(p.render(s,1),/tool_failures_or_invalid_results=1/);assert.doesNotMatch(p.render(s,1),/INJECT_ME/);
});
test('bounded task tracking and stale tool results are conservative',()=>{
  const p=createProjection(),s={};start(p,s);for(let i=0;i<9;i++)result(p,s,'lex_start_task',task('case-'+i));
  assert.match(p.render(s,2),/multiple_tasks=8/);assert.match(p.render(s,2),/tracking_overflow=true/);
  p.observe(s,event('tool/call',{turn:1,step:1,name:'lex_search',callId:'late'}));p.observe(s,event('step/end',{turn:1,step:1}));p.observe(s,event('tool/result',{turn:1,step:1,message:{role:'tool',toolCallId:'late',content:[{type:'text',text:'{"scope":"explicit_source_ids","items":[]}'}]}}));
  assert.doesNotMatch(p.render(s,2),/latest_search_hits/);
});

function stop(p,s,step=2,kind='stop',turn=1){
  p.observe(s,event('assistant/message',{turn,step,stream:[{type:'chunk',chunk:{type:'finish',reason:{kind}}}]}));
  p.observe(s,event('step/end',{turn,step}));
}
function draftFixture(body=task('a')){const p=createProjection(),s={};start(p,s);result(p,s,'lex_submit_draft',body);stop(p,s);return {p,s};}
test('deterministic single reservation only for a submitted actionable draft at native normal stop',()=>{
  const {p,s}=draftFixture();assert.deepEqual(p.reserveRepair(s,1,5),{codes:['empty_draft'],remaining:3});
  assert.equal(p.reserveRepair(s,1,24),null);assert.match(p.render(s,24),/native_repair_dispatches=1/);
  start(p,s,2);assert.equal(p.reserveRepair(s,2,24),null);
});
test('no continuation for insufficient budget, unresolved-only or approved tasks',()=>{
  for(const body of [task('a','awaiting_review',[]),task('a','unverified',[{code:'open_questions'}]),task('a','unverified',[{code:'unknown'},{code:'empty_draft'}])]){
    const {p,s}=draftFixture(body);assert.equal(p.reserveRepair(s,1,24),null);
  }
  const {p,s}=draftFixture();assert.equal(p.reserveRepair(s,1,4),null);assert.deepEqual(p.reserveRepair(s,1,0),{codes:['empty_draft'],remaining:null});
});
test('no repair on initial task, another case, new user input or failed/truncated request',()=>{
  const p=createProjection(),s={};start(p,s);result(p,s,'lex_start_task',task('a'));stop(p,s);assert.equal(p.reserveRepair(s,1,24),null);
  for(const mutate of [
    (p,s)=>result(p,s,'lex_resume_task',task('b'),{step:3}),
    (p,s)=>p.observe(s,event('user/message',{source:{kind:'user'}})),
    (p,s)=>result(p,s,'lex_search',{}, {step:3,error:true}),
    (p,s)=>stop(p,s,3,'max-tokens'),
    (p,s)=>p.observe(s,event('assistant/attempt',{turn:1,step:3})),
    (p,s)=>result(p,s,'lex_resume_task',task('a'),{step:3})
  ]){const {p,s}=draftFixture();mutate(p,s);assert.equal(p.reserveRepair(s,1,24),null);}
});
