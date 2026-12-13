"""Launcher contract tests, not DSH runtime tests."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from lex_harness import distribution as launcher


class NativeDistributionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)/'distribution with spaces'
        self.root.mkdir()
        (self.root/'dsh-runtime').mkdir()
        (self.root/'dsh-runtime/package-lock.json').write_text(json.dumps({'packages':{'node_modules/@deepseek-ai/dsh':{'version':launcher.PIN}}}))
        (self.root/'dsh-plugin').mkdir()
        (self.root/'dsh-plugin/plugin.mjs').write_text('// fixture')
        (self.root/'dsh-plugin/runtime-policy.mjs').write_text('// policy fixture')
        (self.root/'skills/law').mkdir(parents=True)
        (self.root/'skills/law/SKILL.md').write_text('fixture')
        self.patch_path = self.root/'patch.json'

    def options(self,*args,native_args=()):
        opts=launcher.parser().parse_args(['--node','/fixture/node',*args]);opts.native_args=list(native_args);return opts

    def test_node_range(self):
        for v in ['v24.22.3','v24.24.0','v26.13.1','v27.0.0']:
            self.assertTrue(launcher.node_supported(v),v)
        for v in ['v22.16.0','v24.22.2','v25.9.9','v26.13.0','v26.13.1-rc.1','']:
            self.assertFalse(launcher.node_supported(v),v)

    def test_requires_pinned_package_and_binary(self):
        with patch.object(launcher.subprocess,'check_output',return_value='v24.22.3\n'):
            self.assertFalse(launcher.runtime_info(self.root,'node')['ready'])
            package=self.root/'dsh-runtime/node_modules/@deepseek-ai/dsh'
            (package/'lib').mkdir(parents=True)
            (package/'lib/bin.js').touch()
            (package/'package.json').write_text('{"version":"wrong"}')
            self.assertFalse(launcher.runtime_info(self.root,'node')['ready'])
            (package/'package.json').write_text(json.dumps({'version':launcher.PIN}))
            self.assertTrue(launcher.runtime_info(self.root,'node')['ready'])
            (self.root/'dsh-runtime/package-lock.json').write_text('{}')
            self.assertFalse(launcher.runtime_info(self.root,'node')['ready'])

    def test_default_native_profile_and_additive_patch(self):
        command,cwd,env=launcher.prepare(self.root,self.options(native_args=['--patch','my-plugin.json','--no-open']),self.patch_path,{'LEX_DSH_LEGAL_ONLY':'1','LEX_DSH_TASK_SCOPE':'other','DSH_HOME':'old'})
        self.assertEqual(command[2:],[ 'web','--patch',str(self.patch_path),'--patch','my-plugin.json','--no-open'])
        self.assertEqual(json.loads(self.patch_path.read_text()),[{'insert':[{'id':'lex-harness','name':str(self.root/'dsh-plugin/plugin.mjs')}, {'id':'lex-runtime-policy','name':str(self.root/'dsh-plugin/runtime-policy.mjs')}]}])
        self.assertNotIn('LEX_DSH_LEGAL_ONLY',env)
        self.assertNotEqual(env['LEX_DSH_TASK_SCOPE'],'other')
        self.assertEqual(env['DSH_HOME'],str(self.root/'data/dsh'))
        self.assertNotIn('LEX_DSH_SOURCE_IDS',env)
        self.assertEqual(env['LEX_NATIVE_MAX_STEPS'],'24')
        self.assertTrue((cwd/'.agents/skills/law/SKILL.md').exists())

    def test_general_mode_preserves_native_args_and_has_no_lex_patch(self):
        command,cwd,env=launcher.prepare(self.root,self.options('--mode','general','--profile','headless',native_args=['--patch','third.json','run task']),self.patch_path,{'LEX_DSH_LEGAL_ONLY':'1','LEX_DSH_TASK_SCOPE':'x','LEX_NATIVE_MAX_STEPS':'1'})
        self.assertEqual(command[2:],['headless','--patch','third.json','run task'])
        self.assertFalse(self.patch_path.exists())
        self.assertFalse((cwd/'.agents').exists())
        self.assertNotIn('LEX_DSH_TASK_SCOPE',env)
        self.assertNotIn('LEX_DSH_LEGAL_ONLY',env)
        self.assertNotIn('LEX_NATIVE_MAX_STEPS',env)

    def test_explicit_policy_budget(self):
        for limit in ('0','1','64'):
            _,_,env=launcher.prepare(self.root,self.options('--max-steps',limit),self.patch_path,{})
            self.assertEqual(env['LEX_NATIVE_MAX_STEPS'],limit)
        with self.assertRaises(ValueError):
            launcher.prepare(self.root,self.options('--mode','general','--max-steps','3'),self.patch_path,{})

    def test_missing_policy_fails(self):
        (self.root/'dsh-plugin/runtime-policy.mjs').unlink()
        with self.assertRaisesRegex(ValueError,'执行策略'):
            launcher.prepare(self.root,self.options(),self.patch_path,{})

    def test_workspace_isolation_and_explicit_sources(self):
        a=self.root/'a';b=self.root/'b';a.mkdir();b.mkdir()
        env={'LEX_DSH_SOURCE_IDS':'explicit'}
        _,_,one=launcher.prepare(self.root,self.options('--workspace',str(a)),self.patch_path,env)
        _,_,again=launcher.prepare(self.root,self.options('--workspace',str(a),'--legal-only'),self.patch_path,env)
        _,_,two=launcher.prepare(self.root,self.options('--workspace',str(b)),self.patch_path,env)
        self.assertEqual(one['LEX_DSH_TASK_SCOPE'],again['LEX_DSH_TASK_SCOPE'])
        self.assertNotEqual(one['LEX_DSH_TASK_SCOPE'],two['LEX_DSH_TASK_SCOPE'])
        self.assertEqual(two['LEX_DSH_SOURCE_IDS'],'explicit')
        self.assertEqual(again['LEX_DSH_LEGAL_ONLY'],'1')
        self.assertFalse((a/'.agents').exists())

    def test_explicit_skill_conflict_never_overwrites(self):
        a=self.root/'a';a.mkdir()
        launcher.prepare(self.root,self.options('--workspace',str(a),'--seed-skills'),self.patch_path,{})
        dest=a/'.agents/skills/law/SKILL.md';dest.write_text('user custom')
        with self.assertRaisesRegex(ValueError,'未覆盖'):
            launcher.prepare(self.root,self.options('--workspace',str(a),'--seed-skills'),self.patch_path,{})
        self.assertEqual(dest.read_text(),'user custom')

    def test_repair_toggle_is_legal_only_and_does_not_inherit_hidden_state(self):
        _,_,env=launcher.prepare(self.root,self.options(),self.patch_path,{'LEX_NATIVE_AUTO_REPAIR':'0'})
        self.assertEqual(env['LEX_NATIVE_AUTO_REPAIR'],'1')
        _,_,env=launcher.prepare(self.root,self.options('--no-auto-repair'),self.patch_path,{})
        self.assertEqual(env['LEX_NATIVE_AUTO_REPAIR'],'0')
        _,_,env=launcher.prepare(self.root,self.options('--mode','general'),self.patch_path,{'LEX_NATIVE_AUTO_REPAIR':'1'})
        self.assertNotIn('LEX_NATIVE_AUTO_REPAIR',env)
        with self.assertRaises(ValueError):
            launcher.prepare(self.root,self.options('--mode','general','--no-auto-repair'),self.patch_path,{})

    def test_no_fallback_when_runtime_missing(self):
        with patch.object(launcher,'ROOT',self.root),patch.object(launcher,'runtime_info',return_value={'ready':False}),patch.object(launcher.subprocess,'call') as run:
            self.assertEqual(launcher.main([]),2);run.assert_not_called()

    def test_real_dispatch_contract_and_cleanup_with_fake_host(self):
        with patch.object(launcher,'ROOT',self.root),patch.object(launcher,'runtime_info',return_value={'ready':True}),patch.object(launcher.subprocess,'call') as run:
            observed=[]
            def inspect(cmd,**kwargs):
                path=Path(cmd[cmd.index('--patch')+1]);self.assertTrue(path.exists());observed.append(path)
                self.assertEqual(cmd[-2:],['--json','case']);self.assertEqual(kwargs['env']['LEX_PYTHON'],launcher.sys.executable)
                return 7
            run.side_effect=inspect
            self.assertEqual(launcher.main(['--profile','headless','--','--json','case']),7)
            self.assertFalse(observed[0].exists())

    def test_reject_incompatible_profile_without_silent_fallback(self):
        with self.assertRaisesRegex(ValueError,'sdk-minimal'):
            launcher.prepare(self.root,self.options('--profile','sdk-minimal'),self.patch_path,{})

if __name__ == '__main__': unittest.main()
