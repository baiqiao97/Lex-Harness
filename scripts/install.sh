#!/bin/sh
set -eu
cd "$(dirname "$0")"
"${LEX_BOOTSTRAP_PYTHON:-python3}" -m venv .venv
.venv/bin/python -m pip install --force-reinstall --no-index --find-links wheels lex-harness==0.1.3
.venv/bin/python -m lex_harness --version
