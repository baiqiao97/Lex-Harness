"""Regression tests for installed evaluation and release fingerprints."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from evaluation import runtime_paths as paths
from evaluation.experiment_v3 import freeze, load_frozen
from evaluation.compare_reasoning import pilot_cases
from lex_harness.model import configuration

class InstalledRuntimeTests(unittest.TestCase):
    def test_imported_package_digest_survives_relocation(self):
        initial = paths.code_digest()
        with tempfile.TemporaryDirectory() as d:
            target = Path(d)/'site-packages'/'lex_harness'
            shutil.copytree(paths.PACKAGE,target,ignore=shutil.ignore_patterns('__pycache__'))
            with patch.multiple(paths,PACKAGE=target,CORPUS=target/'resources/public-sources.json'):
                self.assertEqual(paths.code_digest(),initial)
                (target/'model.py').write_bytes((target/'model.py').read_bytes()+b'\n# fixture change\n')
                self.assertNotEqual(paths.code_digest(),initial)

    def test_missing_runtime_fails_closed(self):
        with tempfile.TemporaryDirectory() as d,patch.object(paths,'PACKAGE',Path(d)):
            with self.assertRaises(ValueError): paths.code_digest()

    def test_frozen_run_rejects_changed_installed_kernel(self):
        settings=configuration({'endpoint':'http://127.0.0.1:1/v1','name':'fixture'})
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'run';freeze(root,settings,[pilot_cases()[0]])
            target=Path(d)/'site-packages'/'lex_harness'
            shutil.copytree(paths.PACKAGE,target,ignore=shutil.ignore_patterns('__pycache__'))
            with patch.multiple(paths,PACKAGE=target,CORPUS=target/'resources/public-sources.json'):
                load_frozen(root)
                (target/'model.py').write_bytes((target/'model.py').read_bytes()+b'\n# fixture\n')
                with self.assertRaisesRegex(ValueError,'code/corpus/date changed'): load_frozen(root)
