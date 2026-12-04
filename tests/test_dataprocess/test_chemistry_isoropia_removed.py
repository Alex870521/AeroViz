"""isoropia() was removed in 0.7.0 (no bundled Fortran solver any more).

It must stay importable and fail loudly with the way forward, so code written
against 0.6.x breaks with instructions instead of an AttributeError.
"""
import pandas as pd
import pytest

from AeroViz import isoropia
from AeroViz.chemistry import ISORROPIA_HELP


def test_isoropia_raises_with_migration_help():
    df = pd.DataFrame({'SO42-': [8.0]})
    with pytest.raises(NotImplementedError) as err:
        isoropia(df)
    msg = str(err.value)
    assert 'AeroViz>=0.6,<0.7' in msg
    assert ISORROPIA_HELP in msg


def test_help_page_exists():
    from pathlib import Path
    page = Path(__file__).resolve().parents[2] / 'docs' / 'guide' / 'isorropia.md'
    assert page.is_file()
    assert ISORROPIA_HELP.endswith('/guide/isorropia/')


def test_no_compiled_extension_left():
    import AeroViz
    from pathlib import Path
    root = Path(AeroViz.__file__).parent
    assert not list(root.rglob('*.so')) and not list(root.rglob('*.pyd'))
    assert not (root / 'dataProcess' / 'Chemistry' / '_isorropia').exists()
