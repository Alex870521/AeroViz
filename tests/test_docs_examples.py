"""Guards against doc examples that cannot run as written.

Scans the ```python blocks of ``docs/**/*.md`` for mistakes that once shipped:

* ``RawDataReader(...)`` given ``start``/``end`` positionally — the 3rd and 4th
  positional parameters are ``reset`` and ``qc``, so the dates land there.
* ``'PM25'`` as a column name — the bundled demo data and the readers call it
  ``PM2.5``.

A block can opt out with a ``# docs-guard: skip`` line (e.g. one that shows
the wrong form on purpose).
"""
import ast
import re
from pathlib import Path

import pytest

DOCS = Path(__file__).resolve().parents[1] / 'docs'
BLOCK = re.compile(r'```python\n(.*?)```', re.S)
SKIP = '# docs-guard: skip'


def _blocks():
    for md in sorted(DOCS.rglob('*.md')):
        text = md.read_text(encoding='utf-8')
        for m in BLOCK.finditer(text):
            code = m.group(1)
            if SKIP in code:
                continue
            line = text.count('\n', 0, m.start()) + 2
            yield pytest.param(code, id=f'{md.relative_to(DOCS)}:{line}')


BLOCKS = list(_blocks())


def _calls(code):
    """RawDataReader calls in ``code``; blocks that don't parse yield none."""
    try:
        tree = ast.parse(code)
    except SyntaxError:  # snippets with ``...`` placeholders etc.
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else getattr(f, 'attr', None)
            if name == 'RawDataReader':
                yield node


def test_docs_have_python_blocks():
    assert len(BLOCKS) > 50


@pytest.mark.parametrize('code', BLOCKS)
def test_rawdatareader_dates_are_keywords(code):
    for call in _calls(code):
        assert len(call.args) <= 2, (
            f'RawDataReader called with {len(call.args)} positional args (line '
            f'{call.lineno}); pass start=/end= (and reset/qc) as keywords')


@pytest.mark.parametrize('code', BLOCKS)
def test_no_pm25_without_dot(code):
    assert not re.search(r"""['"]PM25['"]""", code), "column is 'PM2.5', not 'PM25'"


# ── instrument pages: "At a glance" must agree with the overview table ──
INSTRUMENTS = DOCS / 'api' / 'instruments'


def _overview_rows():
    text = (INSTRUMENTS / 'index.md').read_text(encoding='utf-8')
    rows = {}
    for m in re.finditer(r'^\| \*\*([\w-]+)\*\* \|([^|]*)\|([^|]*)\|([^|]*)\|$', text, re.M):
        rows[m.group(1)] = tuple(c.strip() for c in m.groups()[1:])
    return rows


def _glance(page):
    text = page.read_text(encoding='utf-8')
    if '## At a glance' not in text:
        return None
    block = text.split('## At a glance', 1)[1].split('\n## ', 1)[0]
    cells = dict(re.findall(r'^\| ([^|]+?) \| ([^|]+?) \|$', block, re.M))
    return cells


OVERVIEW = _overview_rows()


@pytest.mark.parametrize('inst', sorted(OVERVIEW))
def test_at_a_glance_matches_overview(inst):
    pages = list(INSTRUMENTS.glob(f'*/{inst}.md'))
    assert len(pages) == 1, inst
    glance = _glance(pages[0])
    assert glance is not None, f'{inst}.md has no "At a glance" section'
    resolution, files, rules = OVERVIEW[inst]
    assert glance['QC rules'] == rules
    assert glance['Native resolution'].startswith(resolution)
    norm = lambda s: s.replace('`', '').replace(' ', '')
    assert norm(glance['Files']) == norm(files)
