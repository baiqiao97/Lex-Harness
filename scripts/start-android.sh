#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
    printf '%s\n' '请先运行 sh install.sh。' >&2
    exit 1
fi
if [[ "${1:-}" == '--deepseek' ]]; then
    shift
    if [[ -z "${LEX_DEEPSEEK_API_KEY:-}" ]]; then
        if [[ ! -t 0 ]]; then
            printf '%s\n' '请在终端运行或先配置 LEX_DEEPSEEK_API_KEY。' >&2
            exit 1
        fi
        read -r -s -p 'DeepSeek 官方 API Key（输入隐藏，可留空使用离线模式） ' LEX_DEEPSEEK_API_KEY
        printf '\n'
    fi
    export LEX_DEEPSEEK_API_KEY
fi
umask 077
export LEX_HOME="${LEX_HOME:-$(pwd)/data}"
exec .venv/bin/python -m lex_harness serve "$@"
