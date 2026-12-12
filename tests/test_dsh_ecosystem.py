import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.dsh_ecosystem_smoke import check_inventory, isolated_env, LEX_TOOLS


class EcosystemContractTests(unittest.TestCase):
    def fixtures(self):
        baseline = ['read', 'write', 'ecosystem_probe']
        return {'baseline':baseline[:], 'general':baseline[:], 'legal':baseline+sorted(LEX_TOOLS)}

    def test_preserves_all_native_tools(self):
        self.assertEqual(set(check_inventory(self.fixtures())['legal']), {'read','write','ecosystem_probe'}|LEX_TOOLS)

    def test_lost_native_tool_blocks_acceptance(self):
        inv = self.fixtures(); inv['legal'].remove('write')
        with self.assertRaisesRegex(ValueError,'Legal mode'): check_inventory(inv)

    def test_general_mode_contamination_blocks_acceptance(self):
        inv = self.fixtures(); inv['general'].append('lex_search')
        with self.assertRaisesRegex(ValueError,'General mode'): check_inventory(inv)

    def test_missing_or_duplicate_tool_fails(self):
        inv = self.fixtures(); inv['baseline'].remove('ecosystem_probe')
        with self.assertRaisesRegex(ValueError,'Missing'): check_inventory(inv)
        inv = self.fixtures(); inv['legal'].append('read')
        with self.assertRaisesRegex(ValueError,'Duplicate'): check_inventory(inv)

    def test_partial_results_are_not_pass(self):
        inv = self.fixtures(); del inv['legal']
        with self.assertRaisesRegex(ValueError,'Three'): check_inventory(inv)

    def test_no_inherited_api_key_or_native_config(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ',{'DEEPSEEK_API_KEY':'fixture','DSH_HOME':'old','LEX_DSH_LEGAL_ONLY':'1','PATH':'fixture-path'}):
            env=isolated_env(Path(tmp))
            for key in ['DEEPSEEK_API_KEY','DSH_HOME','LEX_DSH_LEGAL_ONLY']:
                self.assertNotIn(key,env)
            self.assertEqual(env['PATH'],'fixture-path')
            self.assertTrue(Path(env['HOME']).is_dir())
