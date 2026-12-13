// Deterministic transport for native-host compatibility, not a capability benchmark.
import { pathToFileURL } from 'node:url';
import { writeFileSync, appendFileSync } from 'node:fs';
const { LlmAdapter } = await import(pathToFileURL(process.env.LEX_TEST_DSH_LLM).href);
export const name = 'lex-ecosystem-transport';
export const inject = ['llm'];
const marker = 'LEX_NATIVE_ECOSYSTEM_OK';
class Transport extends LlmAdapter {
  async resolveModel(provider, model) {
    return { provider, id: model, name: model, reasoning: { efforts: [{id:'off',name:'Off'}], defaultEffort:'off' } };
  }
  async *call(id, name, args) {
    const parameters = JSON.stringify(args);
    yield {type:'block-start',index:0,blockType:'tool-call'};
    yield {type:'tool-call-delta',index:0,id,name,argumentsDelta:parameters};
    yield {type:'block-end',index:0,block:{type:'tool-call',id,name,arguments:parameters}};
    yield {type:'finish',reason:{kind:'tool-calls'}};
  }
  async *answer(text) {
    yield {type:'block-start',index:0,blockType:'text'};
    yield {type:'text-delta',index:0,text};
    yield {type:'block-end',index:0,block:{type:'text',text}};
    yield {type:'finish',reason:{kind:'stop'}};
  }
  async *stream(options) {
    const results = options.messages.filter(m=>m.role==='tool');
    const tools = (options.tools || []).map(t=>t.name).sort();
    const totalRequest=(this.requests||0)+1;this.requests=totalRequest;
    const titleRequest=options.messages.some(m=>m.source?.kind==='dsh-session-title-llm');
    const completed=titleRequest?(this.agentRequests||0):(this.agentRequests||0);
    appendFileSync(process.env.LEX_ECOSYSTEM_CALLS, JSON.stringify({n:totalRequest,kind:titleRequest?'session-title':'agent',agentStep:completed,mode:process.env.LEX_ECOSYSTEM_MODE,toolResults:results.map(m=>m.toolCallId||m.source?.callId||'unknown'),toolResultCount:results.length,messageCount:options.messages.length,messageRoles:options.messages.map(m=>m.role),messageSources:options.messages.map(m=>m.source?.kind||m.role),tools:tools,repairMessages:options.messages.filter(m=>m.source?.kind==='lex-review-continuation').length})+'\n');
    if (titleRequest) { yield* this.answer('Lex native smoke'); return; }
    this.agentRequests=completed+1;
    const legal = process.env.LEX_ECOSYSTEM_MODE === 'legal';
    const autoRepair = legal && process.env.LEX_ECOSYSTEM_AUTO_REPAIR !== '0';
    const repairs=options.messages.filter(m=>m.role==='user'&&m.source?.kind==='lex-review-continuation');
    if(repairs.length>1||(!autoRepair&&repairs.length))throw new Error('Unexpected automatic continuation');
    const snapshots = options.messages.filter(m=>m.role==='user').flatMap(m=>m.content.filter(p=>p.type==='text').map(p=>p.text)).filter(t=>t.includes('Lex current-turn verification state v1'));
    const latest = snapshots.at(-1) || '';
    if (!legal && snapshots.length) throw new Error('Dynamic Lex context leaked into native/general mode');
    if (legal && (!latest || !latest.includes('completed_steps='+completed+';'))) throw new Error('Native dynamic context step coordinate incorrect: '+completed);
    const markerPresent = JSON.stringify(options.messages).includes('Lex legal reasoning protocol v1');
    if (!results.length && markerPresent !== legal) throw new Error('Incorrect native policy prompt visibility');
    const names = ['lex_search','lex_check_citation','lex_start_task','lex_submit_draft','lex_resume_task'];
    if (!results.length) {
      if (!tools.includes('read') || !tools.includes('ecosystem_probe')) throw new Error('Missing native/extension tool');
      if (names.some(n=>tools.includes(n)!==legal)) throw new Error('Wrong legal tool visibility');
      writeFileSync(process.env.LEX_ECOSYSTEM_INVENTORY, JSON.stringify(tools), {flag:'wx'});
      yield* this.call('native-read','read',{file_path:'native-fixture.txt'}); return;
    }
    const result = i=>results[i].content.filter(p=>p.type==='text').map(p=>p.text).join('\n');
    if (!result(0).includes('LEX_NATIVE_FILE_FIXTURE')) throw new Error('Native read did not return fixture');
    if (process.env.LEX_ECOSYSTEM_BUDGET_PROBE === '1') {yield* this.call('budget-read-'+results.length,'read',{file_path:'native-fixture.txt'}); return;}
    if (results.length===1) {yield* this.call('extension-probe','ecosystem_probe',{value:'native-coexistence'}); return;}
    if (!result(1).includes('LEX_EXTENSION_FIXTURE:native-coexistence')) throw new Error('Extension result missing');
    if (legal && results.length===2) {yield* this.call('legal-search','lex_search',{query:'诚信原则',date:'2026-12-09'}); return;}
    if (legal) {
      const found=JSON.parse(result(2));
      if (found.scope!=='explicit_source_ids' || found.items[0]?.locator!=='第七条') throw new Error('Legal retrieval result missing');
      if (!latest.includes('latest_search_hits=1; non_effective_or_unknown=0')) throw new Error('Retrieval state not projected into native context');
      if (results.length===3) {yield* this.call('legal-task','lex_start_task',{question:'诚信原则',kind:'reason',date:'2026-12-09'});return;}
      const task=JSON.parse(result(3));
      if (task.state!=='unverified'||task.evidence.length!==1||!latest.includes('task_state=unverified; evidence_count=1;')||!latest.includes('execution_plan=needs_human_review')||!latest.includes('execution_edges=scope>retrieval')) throw new Error('Task state or issue graph not projected into native context');
      if (results.length===4) {
        if (!latest.includes('open_questions') || !latest.includes('empty_draft')) throw new Error('Initial audit gaps not projected');
        yield* this.call('legal-draft','lex_submit_draft',{task_id:task.task_id,draft:{claims:[],counterarguments:[],assumptions:[],open_questions:[]}});return;
      }
      const revised=JSON.parse(result(4));
      if (results.length===5) {
        if (revised.issues.some(i=>i.code==='open_questions')||latest.includes('open_questions')||!latest.includes('empty_draft')||!latest.includes('execution_plan=needs_revision')||!latest.includes('auto_actions=complete_draft')) throw new Error('Latest audit did not replace previous gaps or update issue graph');
        if(autoRepair && repairs.length===0){yield* this.answer('LEX_PROVISIONAL_DRAFT');return;}
        if(autoRepair){
          if(!latest.includes('native_repair_dispatches=1')||!JSON.stringify(repairs[0].content).includes('empty_draft')||!JSON.stringify(repairs[0].content).includes('complete_draft'))throw new Error('Native review continuation missing structured defects');
          yield* this.call('legal-repair','lex_submit_draft',{task_id:task.task_id,draft:{claims:[],counterarguments:[],assumptions:[],open_questions:['缺少必要事实，仍待核对。']}});return;
        }
      }
      if(results.length===6){
        const again=JSON.parse(result(5));
        if(!autoRepair||repairs.length!==1||!again.issues.some(i=>i.code==='empty_draft')||!latest.includes('native_repair_dispatches=1')||!latest.includes('open_questions'))throw new Error('Repair result or bounded continuation incorrect');
      }
    }
    if (results.length!==(legal?(autoRepair?6:5):2)) throw new Error('Unexpected tool sequence');
    yield* this.answer(marker);
  }
}
export function apply(ctx) {ctx.llm.registerAdapter(['lex-ecosystem'],new Transport());}
