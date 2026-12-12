#!/bin/sh
set -eu
cd "$(dirname "$0")"
export LEX_HOME="${LEX_HOME:-$(pwd)/data}"
exec .venv/bin/python -m lex_harness serve-mobile "$@"
