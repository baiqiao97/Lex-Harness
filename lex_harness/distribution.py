"""Lex distribution entry point: launch the pinned upstream DSH, never a substitute agent."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

def distribution_root():
    explicit = os.environ.get('LEX_DIST_ROOT')
    if explicit:
        return Path(explicit).expanduser().resolve()
    candidates = (Path(__file__).resolve().parents[1], Path(sys.prefix).resolve().parent)
    return next((path for path in candidates if (path/'dsh-runtime/package-lock.json').is_file()), candidates[0])


ROOT = distribution_root()
PIN = '0.2.3-alpha.4'
PROFILES = ('web', 'headless', 'sdk', 'sdk-preset', 'sdk-minimal', 'acp')


def node_supported(version):
    match = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', version.strip())
    if not match:
        return False
    number = tuple(map(int, match.groups()))
    return (number[0] == 24 and number >= (24, 22, 3)) or number >= (26, 13, 1)


def runtime_info(root, node):
    prefix = root / 'dsh-runtime'
    installed = prefix / 'node_modules/@deepseek-ai/dsh'
    binary = installed / 'lib/bin.js'
    manifest = installed / 'package.json'
    version = None
    if node:
        try:
            version = subprocess.check_output([node, '--version'], text=True, timeout=10).strip()
        except (OSError, subprocess.SubprocessError):
            pass
    package_version = None
    try:
        package_version = json.loads(manifest.read_text(encoding='utf-8'))['version']
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        pin = json.loads((prefix/'package-lock.json').read_text(encoding='utf-8'))['packages']['node_modules/@deepseek-ai/dsh']['version']
    except (OSError, ValueError, KeyError, TypeError):
        pin = None
    return {'node': node, 'node_version': version, 'node_supported': node_supported(version or ''),
            'expected_dsh': PIN, 'lock_matches': pin == PIN, 'installed_dsh': package_version,
            'binary_present': binary.is_file(), 'ready': bool(node_supported(version or '') and pin == PIN and package_version == PIN and binary.is_file()),
            'binary': str(binary)}


def seed_skills(root, workspace):
    pairs = [(p, workspace/'.agents/skills'/p.parent.name/'SKILL.md') for p in sorted((root/'skills').glob('*/SKILL.md'))]
    if not pairs:
        raise ValueError('缺少法学 Skills。')
    for src, dest in pairs:
        if dest.exists() and dest.read_bytes() != src.read_bytes():
            raise ValueError(f'技能存在不同内容，未覆盖：{dest}')
    for src, dest in pairs:
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open('xb') as stream:
                stream.write(src.read_bytes())


def prepare(root, opts, patch_path, environ):
    data = Path(opts.data or environ.get('LEX_HOME') or root/'data').expanduser().resolve()
    dsh_home = Path(opts.dsh_home or environ.get('LEX_DSH_HOME') or data/'dsh').expanduser().resolve()
    workspace = Path(opts.workspace or data/'workspaces'/opts.mode).expanduser().resolve()
    if opts.workspace and not workspace.is_dir():
        raise ValueError('显式指定的工作区必须已经存在。')
    workspace.mkdir(parents=True, exist_ok=True)
    dsh_home.mkdir(parents=True, exist_ok=True)
    env = dict(environ)
    env.update(LEX_HOME=str(data), LEX_PYTHON=sys.executable, DSH_HOME=str(dsh_home),
               DSH_AGENTS_HOME=str(dsh_home/'agents'),
               LEX_DSH_ACCOUNT_RUNTIME=str(root/'dsh-runtime'))
    if opts.node:
        env['PATH'] = str(Path(opts.node).resolve().parent) + os.pathsep + env.get('PATH', '')
    env.setdefault('DSH_TELEMETRY_DISABLED', '1')
    # Do not inherit hidden scope/restriction from a different process.
    env.pop('LEX_DSH_LEGAL_ONLY', None)
    env.pop('LEX_DSH_TASK_SCOPE', None)
    env.pop('LEX_NATIVE_MAX_STEPS', None)
    env.pop('LEX_NATIVE_AUTO_REPAIR', None)
    native_args = list(opts.native_args)
    if native_args[:1] == ['--']:
        native_args.pop(0)
    command = [opts.node, str(root/'dsh-runtime/node_modules/@deepseek-ai/dsh/lib/bin.js'), opts.profile]
    if opts.mode == 'legal':
        if opts.profile == 'sdk-minimal':
            raise ValueError('sdk-minimal 不保证包含完整工具服务；法学模式请使用 sdk 等完整 profile。')
        plugin = root/'dsh-plugin/plugin.mjs'
        policy = root/'dsh-plugin/runtime-policy.mjs'
        if not plugin.is_file() or not policy.is_file():
            raise ValueError('缺少法学原生工具桥接或执行策略。')
        env['LEX_NATIVE_MAX_STEPS'] = str(24 if opts.max_steps is None else opts.max_steps)
        env['LEX_NATIVE_AUTO_REPAIR'] = '0' if opts.no_auto_repair else '1'
        if not opts.workspace or opts.seed_skills:
            seed_skills(root, workspace)
        scope = hashlib.sha256((str(data)+'\0'+str(workspace)).encode()).hexdigest()
        env['LEX_DSH_TASK_SCOPE'] = 'lex-'+scope
        if opts.legal_only:
            env['LEX_DSH_LEGAL_ONLY'] = '1'
        patch_path.write_text(json.dumps([{'insert':[{'id':'lex-harness','name':str(plugin)}, {'id':'lex-runtime-policy','name':str(policy)}]}], ensure_ascii=False), encoding='utf-8')
        command += ['--patch', str(patch_path)]
    elif opts.legal_only or opts.seed_skills or opts.max_steps is not None or opts.no_auto_repair:
        raise ValueError('通用模式不接受法学专用限制或技能安装。')
    return command + native_args, workspace, env


def parser():
    p = argparse.ArgumentParser(description='Lex Harness · DSH 原生发行入口。默认运行法学模式 web；-- 后透传原生命令参数。')
    p.add_argument('--version', action='version', version='Lex Harness 0.1.3 / DSH-first 5C.3')
    p.add_argument('action', nargs='?', choices=('run','doctor','install-runtime'), default='run')
    p.add_argument('--mode', choices=('legal','general'), default='legal')
    p.add_argument('--profile', choices=PROFILES, default='web')
    p.add_argument('--workspace')
    p.add_argument('--data')
    p.add_argument('--dsh-home')
    p.add_argument('--node', default=os.environ.get('LEX_NODE') or shutil.which('node'))
    p.add_argument('--seed-skills', action='store_true')
    p.add_argument('--max-steps', type=int, choices=range(65), metavar='0..64', help='法学模式每个原生代理每轮最大步骤数，默认24；0关闭限制（非Token预算）。')
    p.add_argument('--no-auto-repair', action='store_true', help='关闭法学模式的单次自动草稿修正续作。')
    p.add_argument('--legal-only', action='store_true', help='可选严格工具白名单；默认保留原生工具及第三方工具。')
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    split = argv.index('--') if '--' in argv else len(argv)
    opts = parser().parse_args(argv[:split])
    opts.native_args = argv[split+1:]
    if opts.node:
        resolved = shutil.which(opts.node)
        opts.node = str(Path(resolved or opts.node).expanduser().resolve())
    info = runtime_info(ROOT, opts.node)
    if opts.action == 'doctor':
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0 if info['ready'] else 2
    if opts.action == 'install-runtime':
        if not info['node_supported'] or not info['lock_matches']:
            print('需要锁定版本匹配的 Node 与 npm 清单。', file=sys.stderr)
            return 2
        npm = shutil.which('npm')
        if not npm:
            print('未找到 npm。', file=sys.stderr)
            return 2
        env = dict(os.environ)
        env['PATH'] = str(Path(opts.node).resolve().parent) + os.pathsep + env.get('PATH','')
        # npm.cmd needs Windows command dispatch; use npm-cli.js under the selected Node instead if available.
        npm_cli = Path(npm).resolve()
        if os.name == 'nt':
            npm_cli = npm_cli.parent/'node_modules/npm/bin/npm-cli.js'
            if not npm_cli.is_file():
                print('未找到 npm-cli.js，请使用匹配 Node 的 npm。', file=sys.stderr)
                return 2
        else:
            npm_cli = npm_cli.resolve()
        code = subprocess.call([opts.node, str(npm_cli), 'ci', '--no-audit', '--no-fund'], cwd=ROOT/'dsh-runtime', env=env)
        return code or (0 if runtime_info(ROOT, opts.node)['ready'] else 2)
    if not info['ready']:
        print('DSH 原生运行时尚未就绪；不会回退到 Python 工作台。请运行 doctor 检查，再 install-runtime。', file=sys.stderr)
        return 2
    try:
        with tempfile.TemporaryDirectory(prefix='lex-native-') as tmp:
            command, cwd, env = prepare(ROOT, opts, Path(tmp)/'lex-patch.json', os.environ)
            return subprocess.call(command, cwd=cwd, env=env)
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
