"""Actual native-host comparison. Synthetic model, no external API or credentials."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from lex_harness.application import Application
from lex_harness import distribution

LEX_TOOLS = {'lex_search', 'lex_check_citation', 'lex_start_task', 'lex_submit_draft', 'lex_resume_task'}
ROOT = Path(__file__).resolve().parents[1]
MODES = ('baseline', 'general', 'legal')


def check_inventory(inventories):
    if set(inventories) != set(MODES):
        raise ValueError('Three successful modes are required')
    sets = {}
    for mode, inventory in inventories.items():
        if not isinstance(inventory, list) or any(not isinstance(n, str) or not n for n in inventory):
            raise ValueError('Invalid inventory: ' + mode)
        if len(set(inventory)) != len(inventory):
            raise ValueError('Duplicate tool registration: ' + mode)
        sets[mode] = set(inventory)
        if not {'read', 'ecosystem_probe'} <= sets[mode]:
            raise ValueError('Missing native or external fixture: ' + mode)
    baseline = sets['baseline']
    if baseline & LEX_TOOLS or sets['general'] != baseline:
        raise ValueError('General mode does not preserve baseline tools')
    if sets['legal'] != baseline | LEX_TOOLS:
        raise ValueError('Legal mode does not preserve baseline plus Lex tools')
    return {mode: sorted(names) for mode, names in sets.items()}


def isolated_env(temp):
    # Keep basic executable discovery but do not inherit API keys, custom providers or DSH configuration.
    allowed = {'PATH', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATHEXT', 'LANG', 'LC_ALL', 'TZ'}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    home = temp / 'home'
    home.mkdir()
    env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home/'config'),
               XDG_DATA_HOME=str(home/'data'), XDG_CACHE_HOME=str(home/'cache'),
               DSH_TELEMETRY_DISABLED='1', PYTHONUTF8='1', PYTHONPATH=str(ROOT))
    return env


def run_mode(mode, root, node, info, *, budget_probe=False, auto_repair=True):
    with tempfile.TemporaryDirectory(prefix='lex-ecosystem-') as directory:
        temp = Path(directory)
        env = isolated_env(temp)
        workspace = temp/'workspace'
        workspace.mkdir()
        (workspace/'native-fixture.txt').write_text('LEX_NATIVE_FILE_FIXTURE', encoding='utf-8')
        data, dsh = temp/'lex', temp/'dsh'
        inventory = temp/'inventory.json'
        patch = temp/'fixture.json'
        patch.write_text(json.dumps([
            {'id':'llm-deepseek','disabled':True},
            {'id':'agent-default-model','config':{'provider':'lex-ecosystem','model':'lex-ecosystem'}},
            {'insert':[{'id':'lex-ecosystem-model','name':str(root/'tests/dsh_ecosystem_adapter.mjs')},
                       {'id':'lex-ecosystem-extension','name':str(root/'tests/dsh_ecosystem_extension.mjs')}]}
        ]), encoding='utf-8')
        env.update(LEX_DIST_ROOT=str(root), DSH_HOME=str(dsh), DSH_AGENTS_HOME=str(dsh/'agents'),
                   LEX_HOME=str(data), LEX_ECOSYSTEM_MODE=mode, LEX_ECOSYSTEM_INVENTORY=str(inventory),
                   LEX_TEST_DSH_LLM=str(root/'dsh-runtime/node_modules/@deepseek-ai/dsh-llm/lib/index.js'))
        if mode == 'legal':
            app = Application(data)
            source = app.knowledge.import_source({'title':'中华人民共和国民法典','category':'law','version':'2020 公布文本',
                'start':'2021-01-01','publisher':'全国人民代表大会','url':'https://flk.npc.gov.cn/'},
                [('第七条','民事主体从事民事活动，应当遵循诚信原则，秉持诚实，恪守承诺。')])
            app.knowledge.attest(source, 'Synthetic compatibility fixture only')
            env['LEX_DSH_SOURCE_IDS'] = source
        calls = temp/'calls.txt'
        env.update(LEX_ECOSYSTEM_CALLS=str(calls), LEX_ECOSYSTEM_AUTO_REPAIR='1' if auto_repair else '0')
        if not auto_repair and mode != 'legal':
            raise ValueError('Auto-repair opt-out probe requires legal mode')
        if budget_probe:
            if mode != 'legal':
                raise ValueError('Budget probe requires legal mode')
            env.update(LEX_ECOSYSTEM_BUDGET_PROBE='1', LEX_ECOSYSTEM_CALLS=str(calls))
        args = ['--patch',str(patch),'--json','Run deterministic native ecosystem test']
        command = [node, info['binary'], 'headless', *args] if mode == 'baseline' else [
            sys.executable,'-m','lex_harness.distribution','--node',node,'--mode',mode,'--profile','headless',
            '--workspace',str(workspace),'--data',str(data),'--dsh-home',str(dsh),
            *(['--max-steps','2'] if budget_probe else []), *([] if auto_repair else ['--no-auto-repair']),'--',*args]
        run = subprocess.run(command,cwd=workspace,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=100)
        if budget_probe:
            trace = [json.loads(line) for line in calls.read_text(encoding='utf-8').splitlines()] if calls.is_file() else []
            title = [item for item in trace if 'dsh-session-title-llm' in item.get('messageSources', [])]
            agent = [item for item in trace if 'dsh-session-title-llm' not in item.get('messageSources', [])]
            # Some headless clients omit the cancel reason from stdout. Inspect only this
            # synthetic run's own native session files for the persisted cancellation.
            reason = 'LEX_NATIVE_STEP_BUDGET_EXHAUSTED'
            seen = reason in (run.stdout + run.stderr)
            for file in dsh.rglob('*'):
                if not seen and file.is_file() and file.suffix in {'.json','.jsonl','.log'} and file.stat().st_size < 2_000_000:
                    seen = reason in file.read_text(encoding='utf-8',errors='replace')
            if len(agent) != 2 or len(title) != 1 or not seen or 'LEX_NATIVE_ECOSYSTEM_OK' in run.stdout:
                raise RuntimeError(f'Native step limit expected 2 agent requests + 1 session-title request and recorded hook stop; trace={trace!r}')
            return {'agent_model_calls':len(agent),'session_title_requests':len(title),'total_model_requests':len(trace),'stop_reason':reason}
        if run.returncode or 'LEX_NATIVE_ECOSYSTEM_OK' not in run.stdout or not inventory.is_file():
            raise RuntimeError(f'{mode} native smoke failed (exit {run.returncode}); inspect locally with fixture-only credentials')
        trace = [json.loads(line) for line in calls.read_text(encoding='utf-8').splitlines()] if calls.is_file() else []
        title = [item for item in trace if 'dsh-session-title-llm' in item.get('messageSources', [])]
        agent = [item for item in trace if 'dsh-session-title-llm' not in item.get('messageSources', [])]
        expected_agent = (8 if auto_repair else 6) if mode == 'legal' else 3
        if len(agent) != expected_agent or len(title) != 1:
            raise RuntimeError(f'{mode} unexpected request accounting: agent={len(agent)} expected={expected_agent}; title={len(title)} expected=1; trace={trace!r}')
        if ('LEX_PROVISIONAL_DRAFT' in run.stdout) != (mode == 'legal' and auto_repair):
            raise RuntimeError('Native auto-repair stop boundary marker mismatch')
        return {'inventory':json.loads(inventory.read_text(encoding='utf-8')),
                'requests':{'agent':len(agent),'session_title':len(title),'total':len(trace)}}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--node', default=os.environ.get('LEX_NODE') or 'node')
    p.add_argument('--report', type=Path, required=True)
    opts = p.parse_args()
    info = distribution.runtime_info(ROOT, opts.node)
    report = {'schema':1,'status':'failed','real_host':False,'synthetic_model':True,'expected_dsh':distribution.PIN,
              'node_version':info['node_version'],'runtime_ready':info['ready'],'inventories':{}}
    try:
        if not info['ready']:
            raise RuntimeError('Pinned native DSH runtime not ready')
        mode_runs = {mode:run_mode(mode, ROOT, opts.node, info) for mode in MODES}
        report['inventories'] = check_inventory({mode:mode_runs[mode]['inventory'] for mode in MODES})
        report['request_accounting'] = {mode:mode_runs[mode]['requests'] for mode in MODES}
        report['native_context'] = {'status':'passed','synthetic_model':True,'assertions':['legal mode only','native step coordinates','actual retrieval result','actual task audit','latest audit supersedes previous snapshot','bounded issue graph and dependency edges in native context']}
        report['native_policy'] = run_mode('legal', ROOT, opts.node, info, budget_probe=True)
        disabled = run_mode('legal', ROOT, opts.node, info, auto_repair=False)
        report['native_repair'] = {'status':'passed','synthetic_model':True,'enabled_agent_requests':mode_runs['legal']['requests']['agent'],'disabled_agent_requests':disabled['requests']['agent'],'session_title_requests_per_run':1,'assertions':['one sourced continuation after native stop','resubmitted draft still audited','no second continuation','explicit opt-out','manual blockers prevent automatic continuation']}
        report.update(status='passed', real_host=True)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        report['error'] = str(error)
    opts.report.parent.mkdir(parents=True, exist_ok=True)
    opts.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(report['status'], report.get('error','native tools, external plugin, legal execution policy and dynamic context passed'))
    return 0 if report['status']=='passed' else 2


if __name__ == '__main__':
    raise SystemExit(main())
