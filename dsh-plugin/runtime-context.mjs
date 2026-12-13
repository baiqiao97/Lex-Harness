// Native session-event projection. Never copy retrieved text or model-authored
// claims into the operational context; expose bounded counters/enums only.
export const CONTEXT_MARKER = 'Lex current-turn verification state v1';
const taskTools = new Set(['lex_start_task','lex_submit_draft','lex_resume_task']);
const allowedTools = new Set([...taskTools,'lex_search','lex_check_citation']);
const taskStates = new Set(['queued','running','interrupted','error','unverified','awaiting_review','complete']);
const issueCodes = new Set(['empty_draft','section_empty','open_questions','source_missing','source_corrected','integrity_failed','publication_unresolved','source_unattested','metadata_mismatch','quote_mismatch','wrong_source_type','invalid_comparison_date','ineffective_version','broken_counterargument','counterargument_repetition','cyclic_evidence','broken_premise','unsupported_claim','missing_premises','missing_counterargument','missing_legal_basis','missing_literature','prior_law_condition_mismatch','case_identifier_unverified','named_article_unverified','article_unverified','counter_case_identifier_unverified','counter_named_article_unverified','counter_article_unverified']);
// Only known, actionable structural defects; unknown issues and human review are not repair commands.
const repairCodes=new Set(['empty_draft','section_empty','source_missing','metadata_mismatch','quote_mismatch','wrong_source_type','ineffective_version','broken_counterargument','counterargument_repetition','cyclic_evidence','broken_premise','unsupported_claim','missing_premises','missing_counterargument','missing_legal_basis','missing_literature','case_identifier_unverified','named_article_unverified','article_unverified','counter_case_identifier_unverified','counter_named_article_unverified','counter_article_unverified']);
const MAX_PENDING=128, MAX_TASKS=8, MAX_JSON=512000;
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
      if(!summary||!validId(x.task_id)||!taskStates.has(x.state)||!Array.isArray(x.evidence)){s.errors++;return;}
      if(!s.tasks.has(x.task_id)&&s.tasks.size>=MAX_TASKS){s.overflow=true;return;}
      s.tasks.set(x.task_id,{state:x.state,evidence:Math.min(x.evidence.length,999),...summary,action:call.name,userRevision:s.userRevision,step:call.step});
    }
  }
  function render(session,limit){
    const s=sessions.get(session);if(!s)return '';
    const parts=[CONTEXT_MARKER,`completed_steps=${s.completed}; remaining_before_next_request=${limit===0?'unbounded':Math.max(0,limit-s.completed)}`];
    if(s.search)parts.push(`latest_search_hits=${s.search.hits}; non_effective_or_unknown=${s.search.nonEffective}`);
    if(s.citation)parts.push(`latest_citation=${s.citation.status}; citation_issue_count=${s.citation.count}; citation_issue_codes=${s.citation.codes.join(',')||'none'}; unknown_issue_codes=${s.citation.unknown}`);
    if(s.tasks.size===1){const t=s.tasks.values().next().value;parts.push(`task_state=${t.state}; evidence_count=${t.evidence}; draft_issue_count=${t.count}; draft_issue_codes=${t.codes.join(',')||'none'}; unknown_issue_codes=${t.unknown}`);}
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
    if(t.action!=='lex_submit_draft'||t.state!=='unverified'||t.userRevision!==s.userRevision||t.step>=s.completed||t.unknown)return null;
    const codes=t.codes.filter(c=>repairCodes.has(c));
    if(!codes.length)return null;
    s.repairDispatches++;
    return Object.freeze({codes:Object.freeze(codes),remaining:limit===0?null:limit-s.completed});
  }
  return {observe,render,reserveRepair};
}
