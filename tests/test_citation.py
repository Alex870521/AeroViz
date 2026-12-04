"""CITATION.cff must describe the version pyproject.toml is about to publish.

scripts/sync_citation.py keeps them in step on `cz bump`; this catches a version
changed some other way (hand edit, a bump without the hook).
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_citation_version_matches_pyproject():
    # A regex, not tomllib: that module arrived in Python 3.11 and the suite also
    # runs on 3.10 (the floor job), where importing it failed the whole collection.
    pyproject = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    project = re.search(r'^\[project\]\s*$(.*?)^\[', pyproject, flags=re.M | re.S)
    assert project, 'pyproject.toml has no [project] table'
    version = re.search(r'^version\s*=\s*"([^"]+)"', project.group(1), flags=re.M)
    assert version, 'pyproject.toml [project] has no version'
    cff = (ROOT / 'CITATION.cff').read_text(encoding='utf-8')
    match = re.search(r'^version:\s*(\S+)\s*$', cff, flags=re.M)
    assert match, 'CITATION.cff has no top-level version'
    assert match.group(1) == version.group(1), (
        'CITATION.cff version is stale — run `python scripts/sync_citation.py`')
