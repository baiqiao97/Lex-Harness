"""Resolve the actual imported runtime, including installed wheels, not a guessed checkout."""
import hashlib
from pathlib import Path
import lex_harness

PACKAGE = Path(lex_harness.__file__).resolve().parent
EVALUATION = Path(__file__).resolve().parent
CORPUS = PACKAGE / 'resources' / 'public-sources.json'

def code_digest():
    h = hashlib.sha256()
    files = [(f'lex_harness/{p.relative_to(PACKAGE).as_posix()}', p)
             for p in PACKAGE.rglob('*') if p.is_file() and p.suffix in {'.py', '.mjs'} and '__pycache__' not in p.parts]
    files += [(f'evaluation/{p.relative_to(EVALUATION).as_posix()}', p)
              for p in EVALUATION.glob('*.py')]
    if not any(n == 'lex_harness/model.py' for n, p in files) or not CORPUS.is_file():
        raise ValueError('Missing installed runtime or corpus; cannot freeze experiment.')
    for name, path in sorted(files):
        h.update(name.encode()+b'\0'+path.read_bytes()+b'\0')
    return h.hexdigest()
