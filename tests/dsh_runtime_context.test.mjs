import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createProjection, CONTEXT_MARKER} from '../dsh-plugin/runtime-context.mjs';
const event=(type,data)=>({type,data});
const start=(p,s,turn=1)=>p.observe(s,event('turn/start',{turn}));
function result(p,s,name,body,{turn=1,step=1,id='id',error=false}={}){
  p.observe(s,event('tool/call',{turn,step,name,callId:id}));
  p.observe(s,event('tool/result',{turn,step,message:{role:'tool',toolCallId:id,isError:error,content:[{type:'text',text:JSON.stringify(body)}]}}));
}
function planFor(issues,state='unverified'){
  const codes=issues.map(x=>typeof x==='string'?x:x.code);
  const known=new Set(['empty_draft','section_empty','source_missing','metadata_mismatch','quote_mismatch','wrong_source_type','ineffective_version','article_unverified','named_article_unverified','case_identifier_unverified','counter_article_unverified','counter_named_article_unverified','counter_case_identifier_unverified','broken_premise','missing_premises','cyclic_evidence','unsupported_claim','missing_counterargument','broken_counterargument','counterargument_repetition','missing_legal_basis','missing_literature','open_questions','source_corrected','integrity_failed','publication_unresolved','source_unattested','invalid_comparison_date','prior_law_condition_mismatch','proof_duplicate_obligation','proof_invalid_binding','proof_missing_dependency','proof_missing_obligation','proof_missing_rule_basis','proof_reused_claim','proof_source_invalid','proof_status_mismatch','proof_unknown_obligation']);
  const action={empty_draft:'complete_draft',section_empty:'complete_draft',missing_counterargument:'repair_counterargument',broken_premise:'repair_premise_graph',open_questions:'resolve_fact_gaps'};
  const auto=[...new Set(codes.filter(c=>action[c]&&action[c]!=='resolve_fact_gaps').map(c=>action[c]))].sort();
  const manual=[...new Set(codes.filter(c=>c==='open_questions').map(()=> 'resolve_fact_gaps'))];
  const unknown=codes.filter(c=>!known.has(c)).length;
  if(unknown)manual.push('human_review_unknown_issue');
  const status=state==='complete'?'complete':manual.length?'needs_human_review':auto.length?'needs_revision':'awaiting_human_review';
  const nodes=[['scope','confirm_authorized_scope','done'],['retrieval','retrieve_sources','done'],['reasoning','decompose_and_reason','done'],['draft','compose_draft','done'],['audit','run_program_audit','done']].map(([id,a,s])=>({id,action:a,state:s,issue_count:0}));
  const edges=[['scope','retrieval'],['retrieval','reasoning'],['reasoning','draft'],['draft','audit']];
  for(const a of [...auto,...manual]){nodes.push({id:a,action:a,state:auto.includes(a)?'auto_action':'manual_action',issue_count:codes.filter(c=>action[c]===a).length});edges.push(['audit',a]);}
  if(auto.length){nodes.push({id:'revise',action:'revise_draft',state:manual.length?'blocked':'ready',issue_count:0},{id:'reaudit',action:'rerun_program_audit',state:'pending',issue_count:0});for(const a of [...auto,...manual])edges.push([a,'revise']);edges.push(['revise','reaudit']);}
  nodes.push({id:'human_review',action:'human_review',state:state==='complete'?'done':'required',issue_count:0});edges.push([auto.length?'reaudit':'audit','human_review']);for(const a of manual)edges.push([a,'human_review']);
  return {version:1,status,stage:3,nodes,edges,next_actions:state==='complete'?[]:auto.length?[...auto,'revise_draft','rerun_program_audit']:manual.length?[...manual,'human_review']:['human_review'],auto_actions:auto,manual_actions:manual,issue_count:issues.length,issue_truncated:false,unknown_issue_count:unknown,evidence_count:1,section_count:1,proof_nodes:[],proof_edges:[],proof_unbound:0,human_review_required:state!=='complete'};
}
const task=(id,state='unverified',issues=[{code:'empty_draft'}])=>({task_id:id,state,sections:{analysis:'分析'},evidence:[{text:'PRIVATE_EVIDENCE'}],issues,plan:planFor(issues,state)});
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

test('cyclic or unrecognized execution graphs are rejected rather than injected',()=>{
  const p=createProjection(),s={};start(p,s);const body=task('a');body.plan.edges.push(['human_review','scope']);
  result(p,s,'lex_start_task',body);assert.match(p.render(s,24),/tool_failures_or_invalid_results=1/);assert.doesNotMatch(p.render(s,24),/execution_plan=/);
  const q=createProjection(),t={};start(q,t);const bad=task('b');bad.plan.nodes[0].action='{{INJECT}}';
  result(q,t,'lex_start_task',bad);assert.match(q.render(t,24),/tool_failures_or_invalid_results=1/);assert.doesNotMatch(q.render(t,24),/INJECT/);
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
  const {p,s}=draftFixture();assert.deepEqual(p.reserveRepair(s,1,5),{codes:['empty_draft'],actions:['complete_draft'],remaining:3});
  assert.equal(p.reserveRepair(s,1,24),null);assert.match(p.render(s,24),/native_repair_dispatches=1/);
  start(p,s,2);assert.equal(p.reserveRepair(s,2,24),null);
});
test('no continuation for insufficient budget, unresolved-only or approved tasks',()=>{
  for(const body of [task('a','awaiting_review',[]),task('a','unverified',[{code:'open_questions'}]),task('a','unverified',[{code:'open_questions'},{code:'empty_draft'}]),task('a','unverified',[{code:'unknown'},{code:'empty_draft'}])]){
    const {p,s}=draftFixture(body);assert.equal(p.reserveRepair(s,1,24),null);
  }
  const {p,s}=draftFixture();assert.equal(p.reserveRepair(s,1,4),null);assert.deepEqual(p.reserveRepair(s,1,0),{codes:['empty_draft'],actions:['complete_draft'],remaining:null});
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
