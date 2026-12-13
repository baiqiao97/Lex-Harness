// Native session-event projection. Never copy retrieved text or model-authored
// claims into the operational context; expose bounded counters/enums only.
export const CONTEXT_MARKER = 'Lex current-turn verification state v1';
const taskTools = new Set(['lex_start_task','lex_submit_draft','lex_resume_task']);
const allowedTools = new Set([...taskTools,'lex_search','lex_check_citation']);
const taskStates = new Set(['queued','running','interrupted','error','unverified','awaiting_review','complete']);
const issueCodes = new Set(['empty_draft','section_empty','open_questions','source_missing','source_corrected','integrity_failed','publication_unresolved','source_unattested','metadata_mismatch','quote_mismatch','wrong_source_type','invalid_comparison_date','ineffective_version','broken_counterargument','counterargument_repetition','cyclic_evidence','broken_premise','unsupported_claim','missing_premises','missing_counterargument','missing_legal_basis','missing_literature','prior_law_condition_mismatch','case_identifier_unverified','named_article_unverified','article_unverified','counter_case_identifier_unverified','counter_named_article_unverified','counter_article_unverified','proof_duplicate_obligation','proof_invalid_binding','proof_missing_dependency','proof_missing_obligation','proof_missing_rule_basis','proof_reused_claim','proof_source_invalid','proof_status_mismatch','proof_unknown_obligation']);
// Only known, actionable structural defects; unknown issues and human review are not repair commands.
const repairCodes=new Set(['empty_draft','section_empty','source_missing','metadata_mismatch','quote_mismatch','wrong_source_type','ineffective_version','broken_counterargument','counterargument_repetition','cyclic_evidence','broken_premise','unsupported_claim','missing_premises','missing_counterargument','missing_legal_basis','missing_literature','case_identifier_unverified','named_article_unverified','article_unverified','counter_case_identifier_unverified','counter_named_article_unverified','counter_article_unverified','proof_duplicate_obligation','proof_invalid_binding','proof_missing_dependency','proof_missing_obligation','proof_missing_rule_basis','proof_reused_claim','proof_source_invalid','proof_status_mismatch','proof_unknown_obligation']);
const MAX_PENDING=128, MAX_TASKS=8, MAX_JSON=512000;

const actionIds=new Set(['confirm_authorized_scope','retrieve_sources','decompose_and_reason','compose_draft','run_program_audit','complete_draft','repair_source_reference','repair_premise_graph','repair_counterargument','retrieve_legal_basis','retrieve_literature','resolve_fact_gaps','refresh_source_review','review_temporal_scope','review_proof_graph','human_review_unknown_issue','revise_draft','rerun_program_audit','human_review','resume_task','compose_or_audit']);
const autoActionIds=new Set(['complete_draft','repair_source_reference','repair_premise_graph','repair_counterargument','retrieve_legal_basis','retrieve_literature']);
const planStatuses=new Set(['in_progress','needs_revision','needs_human_review','awaiting_human_review','blocked','complete']);
const nodeStates=new Set(['done','ready','blocked','auto_action','manual_action','pending','required']);
const nodeIds=new Set(['scope','retrieval','reasoning','draft','audit','revise','reaudit','human_review',...actionIds]);
const proofStatuses=new Set(['supported_under_inputs','opposed_under_inputs','undetermined','disputed']);
function boundedPlan(raw,issueSummary,evidenceCount,sectionCount,state){
  if(!raw||raw.version!==1||!planStatuses.has(raw.status)||!Number.isSafeInteger(raw.stage)||raw.stage<0||raw.stage>3)return null;
  if(!Array.isArray(raw.nodes)||raw.nodes.length>32||!Array.isArray(raw.edges)||raw.edges.length>64)return null;
  const ids=new Set();
  for(const n of raw.nodes){
    if(!n||typeof n.id!=='string'||!nodeIds.has(n.id)||ids.has(n.id)||!actionIds.has(n.action)||!nodeStates.has(n.state)||!Number.isSafeInteger(n.issue_count)||n.issue_count<0||n.issue_count>40)return null;
    ids.add(n.id);
  }
  const graphEdges=new Set(),graphDegree=new Map([...ids].map(id=>[id,0])),graphAdj=new Map([...ids].map(id=>[id,[]]));
  for(const e of raw.edges){if(!Array.isArray(e)||e.length!==2||!ids.has(e[0])||!ids.has(e[1])||e[0]===e[1])return null;const key=e.join('>');if(graphEdges.has(key))return null;graphEdges.add(key);graphDegree.set(e[1],graphDegree.get(e[1])+1);graphAdj.get(e[0]).push(e[1]);}
  const graphQueue=[...graphDegree].filter(([,degree])=>degree===0).map(([id])=>id);let graphVisited=0;while(graphQueue.length){const id=graphQueue.shift();graphVisited++;for(const next of graphAdj.get(id)){const degree=graphDegree.get(next)-1;graphDegree.set(next,degree);if(degree===0)graphQueue.push(next);}}if(graphVisited!==ids.size)return null;
  const actionList=(v,max)=>Array.isArray(v)&&v.length<=max&&v.every(x=>actionIds.has(x))&&new Set(v).size===v.length;
  if(!actionList(raw.next_actions,12)||!actionList(raw.auto_actions,8)||!actionList(raw.manual_actions,8)||raw.auto_actions.some(x=>!autoActionIds.has(x)))return null;
  if(!Number.isSafeInteger(raw.issue_count)||raw.issue_count!==issueSummary.count||raw.issue_count>40)return null;
  if(typeof raw.issue_truncated!=='boolean'||!Number.isSafeInteger(raw.unknown_issue_count)||raw.unknown_issue_count!==issueSummary.unknown||raw.unknown_issue_count<0)return null;
  if(!Number.isSafeInteger(raw.evidence_count)||raw.evidence_count!==evidenceCount||!Number.isSafeInteger(raw.section_count)||raw.section_count!==sectionCount)return null;
  if(typeof raw.human_review_required!=='boolean'||raw.human_review_required!==(state!=='complete'))return null;
  if(!Array.isArray(raw.proof_nodes)||raw.proof_nodes.length>8||!Array.isArray(raw.proof_edges)||raw.proof_edges.length>64||!Number.isSafeInteger(raw.proof_unbound)||raw.proof_unbound<0||raw.proof_unbound>8)return null;
  const proofIds=new Set();
  for(const n of raw.proof_nodes){if(!n||typeof n.id!=='string'||!/^p[1-8]$/.test(n.id)||proofIds.has(n.id)||!proofStatuses.has(n.status)||typeof n.bound!=='boolean'||!Number.isSafeInteger(n.dependency_count)||n.dependency_count<0||n.dependency_count>8)return null;proofIds.add(n.id);}
  const proofEdges=new Set(),proofDegree=new Map([...proofIds].map(id=>[id,0])),proofAdj=new Map([...proofIds].map(id=>[id,[]]));
  for(const e of raw.proof_edges){if(!Array.isArray(e)||e.length!==2||!proofIds.has(e[0])||!proofIds.has(e[1])||e[0]===e[1])return null;const key=e.join('>');if(proofEdges.has(key))return null;proofEdges.add(key);proofDegree.set(e[1],proofDegree.get(e[1])+1);proofAdj.get(e[0]).push(e[1]);}
  const proofQueue=[...proofDegree].filter(([,degree])=>degree===0).map(([id])=>id);let proofVisited=0;while(proofQueue.length){const id=proofQueue.shift();proofVisited++;for(const next of proofAdj.get(id)){const degree=proofDegree.get(next)-1;proofDegree.set(next,degree);if(degree===0)proofQueue.push(next);}}if(proofVisited!==proofIds.size)return null;
  if(raw.proof_unbound!==raw.proof_nodes.filter(n=>!n.bound).length)return null;
  return Object.freeze({status:raw.status,stage:raw.stage,nodes:raw.nodes.length,edges:raw.edges.length,
    next:raw.next_actions,auto:raw.auto_actions,manual:raw.manual_actions,issues:raw.issue_count,
    truncated:raw.issue_truncated,unknown:raw.unknown_issue_count,evidence:raw.evidence_count,
    sections:raw.section_count,proofNodes:raw.proof_nodes.length,proofEdges:raw.proof_edges.length,
    proofUnbound:raw.proof_unbound,human:raw.human_review_required,
    graph:raw.edges.map(e=>e.join('>')).join(','),nodeStates:raw.nodes.map(n=>n.id+':'+n.state).join(','),
    proofGraph:raw.proof_edges.map(e=>e.join('>')).join(','),proofStates:raw.proof_nodes.map(n=>n.id+':'+n.status+':'+(n.bound?'bound':'unbound')).join(',')});
}
function nonnegative(n) {return Number.isSafeInteger(n)&&n>=0;}
function validTurn(n) {return nonnegative(n)&&n>0;}
function validId(s) {return typeof s==='string'&&s.length>0&&s.length<=256;}
function issues(raw) {
  if (!Array.isArray(raw)||raw.length>40) return null;
  const codes=new Set();let unknown=0;
  for(const x of raw) {
    const c=typeof x==='string'?x:x?.code;
    if(issueCodes.has(c)) codes.add(c);else unknown++;
  }
  return {count:raw.length,codes:[...codes].sort(),unknown};
}
function decode(message) {
  if(message?.role!=='tool'||message.isError||!Array.isArray(message.content)||message.content.length!==1) return null;
  const part=message.content[0];
  if(part?.type!=='text'||typeof part.text!=='string'||part.text.length>MAX_JSON) return null;
  try {const x=JSON.parse(part.text);return x&&typeof x==='object'&&!Array.isArray(x)?x:null;}catch{return null;}
}
function fresh(turn) {return {turn,completed:0,pending:new Map(),tasks:new Map(),search:null,citation:null,errors:0,overflow:false,userRevision:0,stoppedStep:0,repairDispatches:0,unstable:false};}
export function createProjection() {
  const sessions=new WeakMap();
  function observe(session,event) {
    const d=event?.data;
    if(!d||typeof d!=='object')return;
    if(event.type==='turn/start'&&validTurn(d.turn)){sessions.set(session,fresh(d.turn));return;}
    const s=sessions.get(session);
    if(!s)return;
    // User-message data is a UserMessage, without turn coordinates. A fresh
    // human instruction supersedes an earlier submission's repair eligibility.
    if(event.type==='user/message'){if(d.source?.kind==='user')s.userRevision++;return;}
    if(d.turn!==s.turn)return;
    if(event.type==='assistant/attempt'){s.unstable=true;return;}
    if(event.type==='assistant/message'){
      const finish=Array.isArray(d.stream)?d.stream.at(-1):null;
      if(d.interrupted||finish?.type!=='chunk'||finish.chunk?.type!=='finish'){s.stoppedStep=0;s.unstable=true;return;}
      if(!['stop','tool-calls'].includes(finish.chunk.reason?.kind))s.unstable=true;
      s.stoppedStep=finish.chunk.reason?.kind==='stop'&&validTurn(d.step)?d.step:0;
      return;
    }
    if(event.type==='turn/end'){sessions.delete(session);return;}
    if(event.type==='step/end'&&validTurn(d.step)){s.completed=Math.max(s.completed,d.step);s.pending.clear();return;}
    if(event.type==='tool/call'&&allowedTools.has(d.name)&&validId(d.callId)&&validTurn(d.step)){
      if(s.pending.size>=MAX_PENDING||s.pending.has(d.callId)){s.overflow=true;return;}
      s.pending.set(d.callId,{name:d.name,step:d.step});return;
    }
    if(event.type!=='tool/result')return;
    const m=d.message;const call=s.pending.get(m?.toolCallId);
    if(!call||call.step!==d.step)return;
    s.pending.delete(m.toolCallId);
    const x=decode(m);
    if(!x){s.errors++;return;}
    if(call.name==='lex_search'){
      if(x.scope!=='explicit_source_ids'||!Array.isArray(x.items)||x.items.length>6){s.errors++;return;}
      s.search={hits:x.items.length,nonEffective:x.items.filter(i=>!['effective','not_applicable'].includes(i?.date_state)).length};return;
    }
    if(call.name==='lex_check_citation'){
      const summary=issues(x.issues);
      if(!summary||!['matched','unverified'].includes(x.status)){s.errors++;return;}
      s.citation={status:x.status,...summary};return;
    }
    if(taskTools.has(call.name)){
      const summary=issues(x.issues);
      if(!summary||!validId(x.task_id)||!taskStates.has(x.state)||!Array.isArray(x.evidence)||!x.sections||typeof x.sections!=='object'||Array.isArray(x.sections)){s.errors++;return;}
      const evidenceCount=Math.min(x.evidence.length,999),sectionCount=Math.min(Object.keys(x.sections).length,32);
      const plan=boundedPlan(x.plan,summary,evidenceCount,sectionCount,x.state);
      if(!plan){s.errors++;return;}
      if(!s.tasks.has(x.task_id)&&s.tasks.size>=MAX_TASKS){s.overflow=true;return;}
      s.tasks.set(x.task_id,{state:x.state,evidence:evidenceCount,...summary,plan,action:call.name,userRevision:s.userRevision,step:call.step});
    }
  }
  function render(session,limit){
    const s=sessions.get(session);if(!s)return '';
    const parts=[CONTEXT_MARKER,`completed_steps=${s.completed}; remaining_before_next_request=${limit===0?'unbounded':Math.max(0,limit-s.completed)}`];
    if(s.search)parts.push(`latest_search_hits=${s.search.hits}; non_effective_or_unknown=${s.search.nonEffective}`);
    if(s.citation)parts.push(`latest_citation=${s.citation.status}; citation_issue_count=${s.citation.count}; citation_issue_codes=${s.citation.codes.join(',')||'none'}; unknown_issue_codes=${s.citation.unknown}`);
    if(s.tasks.size===1){const t=s.tasks.values().next().value;parts.push(`task_state=${t.state}; evidence_count=${t.evidence}; draft_issue_count=${t.count}; draft_issue_codes=${t.codes.join(',')||'none'}; unknown_issue_codes=${t.unknown}`);if(t.plan)parts.push(`execution_plan=${t.plan.status}; stage=${t.plan.stage}; graph_nodes=${t.plan.nodes}; graph_edges=${t.plan.edges}; next_actions=${t.plan.next.join(',')||'none'}; auto_actions=${t.plan.auto.join(',')||'none'}; manual_actions=${t.plan.manual.join(',')||'none'}; proof_nodes=${t.plan.proofNodes}; proof_edges=${t.plan.proofEdges}; proof_unbound=${t.plan.proofUnbound}; proof_graph=${t.plan.proofGraph||'none'}; proof_states=${t.plan.proofStates||'none'}; execution_edges=${t.plan.graph}; node_states=${t.plan.nodeStates}; human_review_required=${t.plan.human}`);}
    else if(s.tasks.size>1)parts.push(`multiple_tasks=${s.tasks.size}; task-specific summary withheld to avoid mixing cases`);
    if(s.errors||s.overflow)parts.push(`tool_failures_or_invalid_results=${s.errors}; tracking_overflow=${s.overflow}`);
    if(s.repairDispatches)parts.push(`native_repair_dispatches=${s.repairDispatches}; repair_limit=1`);
    return parts.join('\n');
  }
  // The stop-boundary decision is based exclusively on this session's actual
  // current-turn results. Reserve before enqueuing so repeated hook calls cannot
  // spend another repair cycle. No task identity or source text is exported.
  function reserveRepair(session,turn,limit){
    const s=sessions.get(session);
    if(!s||s.turn!==turn||s.errors||s.overflow||s.unstable||s.pending.size||s.repairDispatches||s.tasks.size!==1)return null;
    if(s.completed<1||s.stoppedStep!==s.completed||(limit!==0&&limit-s.completed<3))return null;
    const t=s.tasks.values().next().value;
    if(t.action!=='lex_submit_draft'||t.state!=='unverified'||t.userRevision!==s.userRevision||t.step>=s.completed||t.unknown||!t.plan||t.plan.status!=='needs_revision'||t.plan.truncated||t.plan.unknown||t.plan.manual.length||!t.plan.human)return null;
    const codes=t.codes.filter(c=>repairCodes.has(c));
    const actions=t.plan.auto.filter(a=>autoActionIds.has(a));
    if(!codes.length||!actions.length)return null;
    s.repairDispatches++;
    return Object.freeze({codes:Object.freeze(codes),actions:Object.freeze(actions),remaining:limit===0?null:limit-s.completed});
  }
  return {observe,render,reserveRepair};
}
