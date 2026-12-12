"""Shared case date and source scope for all seven experimental arms."""
from lex_harness.validation import day

DEFAULT_DATE = '2026-12-10'


def source_names(case):
    if ('source' in case) == ('sources' in case):
        raise ValueError('exactly one of source or sources required')
    names = [case['source']] if 'source' in case else case['sources']
    if not isinstance(names, list) or not 1 <= len(names) <= 7 or any(not isinstance(n,str) or not n for n in names) or len(set(names)) != len(names):
        raise ValueError('invalid case source scope')
    return names


def case_date(case):
    return day(case.get('date', DEFAULT_DATE))


def case_options(app, case):
    names = source_names(case)
    index = {s['identifier']: s for s in app.knowledge.list_sources()}
    if not set(names) <= index.keys():
        raise ValueError('unknown case source')
    sources = [index[n] for n in names]
    options = {k: case[k] for k in ('kind','method','template','question','query') if k in case}
    options.update(on_date=case_date(case), backend='model', source_ids=[s['id'] for s in sources])
    # Existing interpretation workflow intentionally retrieves historical sources.
    return options, sources


def public_scope(case):
    return case['source'] if 'source' in case else source_names(case)
