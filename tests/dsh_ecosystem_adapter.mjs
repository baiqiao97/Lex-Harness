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
  async *stream(options) {
    const results = options.messages.filter(m=>m.role==='tool');
    const tools = (options.tools || []).map(t=>t.name).sort();
    const legal = process.env.LEX_ECOSYSTEM_MODE === 'legal';
    const markerPresent = JSON.stringify(options.messages).includes('Lex legal reasoning protocol v1');
    if (!results.length && markerPresent !== legal) throw new Error('Incorrect native policy prompt visibility');
    if (process.env.LEX_ECOSYSTEM_BUDGET_PROBE === '1') appendFileSync(process.env.LEX_ECOSYSTEM_CALLS, 'call\n');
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
    }
    if (results.length!==(legal?3:2)) throw new Error('Unexpected tool sequence');
    yield {type:'block-start',index:0,blockType:'text'};
    yield {type:'text-delta',index:0,text:marker};
    yield {type:'block-end',index:0,block:{type:'text',text:marker}};
    yield {type:'finish',reason:{kind:'stop'}};
  }
}
export function apply(ctx) {ctx.llm.registerAdapter(['lex-ecosystem'],new Transport());}
