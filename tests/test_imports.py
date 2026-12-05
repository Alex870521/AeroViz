"""Smoke tests for the public AeroViz import surface.

Marked ``dataprocess`` because they exercise the post-processing
namespaces (no reader I/O). Keep cheap — these are intentionally minimal
import-only checks; any heavy compute belongs in
``tests/test_dataprocess/``.
"""
import pytest


pytestmark = pytest.mark.dataprocess


def test_root_package():
    import AeroViz  # noqa: F401


def test_io_and_tools():
    from AeroViz import RawDataReader, DataBase, DataClassifier, group_stats, load_demo, load_demo_psd, plot  # noqa: F401


def test_legacy_dataprocess():
    from AeroViz import DataProcess  # noqa: F401


def test_subnamespaces():
    from AeroViz import chemistry, optical, size, voc  # noqa: F401


def test_chemistry_flat_aliases():
    from AeroViz import (  # noqa: F401
        reconstruct_mass,
        split_oc_ec,
        partition_ratios,
        isoropia,
        volume_ri,
        kappa,
        growth_factor,
    )


def test_optical_flat_aliases():
    from AeroViz import (  # noqa: F401
        optical_basic,
        mie,
        improve,
        gas_extinction,
        retrieve_ri,
        brown_carbon,
        bc_source_apportionment,
        mie_lognormal,
        mie_multimodal,
        scattering_function,
        scattering_function_sd,
        phase_matrix,
        nephelometer_truncation_correction,
        mie_core_shell,
        mie_core_shell_sd,
        iterative_inversion,
        iterative_inversion_sd,
        contour_intersection,
    )


def test_size_flat_aliases():
    from AeroViz import psd_stats, psd_distributions, merge_psd  # noqa: F401


def test_voc_flat_aliases():
    from AeroViz import voc_potentials  # noqa: F401


def test_import_leaves_warning_filters_alone():
    """Importing AeroViz must not change which warnings the caller sees.

    It used to: one module set DeprecationWarning/FutureWarning to 'always',
    and the merge modules ran `filterwarnings("ignore")`, which silenced every
    warning of the importing program. Checked in a fresh interpreter, since
    this process imported AeroViz long ago.
    """
    import subprocess
    import sys
    code = (
        "import warnings\n"
        "before = list(warnings.filters)\n"
        "import AeroViz\n"
        "from AeroViz.dataProcess.SizeDistr.merge import merge_v3, merge_v4\n"
        "import AeroViz.dataProcess.core\n"
        "added = [f for f in warnings.filters if f not in before and 'AeroViz' not in str(f[2])]\n"
        "# third-party imports may add narrow filters; a blanket one has no message/module\n"
        "blanket = [f for f in added if f[1] is None and f[3] is None and f[2] in (Warning, DeprecationWarning, FutureWarning)]\n"
        "assert not blanket, blanket\n"
    )
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
