"""Expose the package version to the theme as ``config.extra.aeroviz_version``.

Read from pyproject.toml (commitizen bumps it there), so the docs build does
not need AeroViz installed.
"""
import tomllib
from pathlib import Path


def on_config(config):
    pyproject = Path(config.config_file_path).parent / 'pyproject.toml'
    with pyproject.open('rb') as f:
        config.extra['aeroviz_version'] = tomllib.load(f)['project']['version']
    return config
