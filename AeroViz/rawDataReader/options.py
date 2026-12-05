"""Option objects for :func:`RawDataReader`: ``QC``, ``Output``, ``Cache``, ``Log``.

``RawDataReader`` grew one keyword per decision until it took 27 of them, with
six more reachable only through ``**kwargs``. These frozen dataclasses
group the decisions by what they are about:

``QC``      how the data is judged
``Output``  which files are written, and where
``Cache``   what is reused from an earlier read
``Log``     what is printed, and what the log file keeps

They hold settings and nothing else — no file is read or written here. Each is
validated when it is built, so a misspelt name fails on that line rather than
ten minutes into a read. Every ``RawDataReader`` argument that takes one also
takes a shorthand (``output='out/'``, ``cache='rebuild'``, ``qc='qc.yaml'``, a
dict, ``False``), turned into the object by its ``coerce`` method, so a short
script never has to import them.
"""
from __future__ import annotations

from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any

__all__ = ['QC', 'Output', 'Cache', 'Log', 'OUTPUT_FILES', 'CACHE_MODES', 'INCLUDE_CHOICES', 'LOG_LEVELS']

# What `Output(files=...)` can name. The first three exist for every
# instrument; the rest are the size-distribution readers' extra files.
OUTPUT_FILES = ('main', 'report', 'intermediate', 'number', 'surface', 'volume', 'stats')
_SIZE_DIST_FILES = ('number', 'surface', 'volume', 'stats')
# Written only when named (or with `files='all'`). The intermediate CSVs are
# large, at native resolution, and a copy of what the pkl cache already holds;
# the surface / volume distributions are the number distribution times
# pi*d^2 and pi*d^3/6, ~70-80 MB each for a year of 6-minute scans.
_OFF_BY_DEFAULT = ('intermediate', 'surface', 'volume')

CACHE_MODES = ('reuse', 'rebuild', 'incremental', 'append')

LOG_LEVELS = ('DEBUG', 'INFO', 'WARNING', 'ERROR')

# What `include=` can add to the returned frame.
INCLUDE_CHOICES = ('qc', 'stats')


def _names(value, what: str, choices: tuple) -> tuple:
    """A tuple of names out of a string or an iterable, checked against ``choices``."""
    if isinstance(value, str):
        value = (value,)
    names = tuple(value)
    unknown = [n for n in names if n not in choices]
    if unknown:
        raise ValueError(f"{what}: unknown {unknown}; choose from {list(choices)}")
    return tuple(dict.fromkeys(names))


@dataclass(frozen=True, repr=False)
class _Options:
    """Shared behaviour: build from a dict, dump to one, print only what differs."""

    @classmethod
    def from_dict(cls, data: dict):
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise TypeError(f"{cls.__name__} got unexpected {sorted(unknown)}; it takes {sorted(known)}")
        return cls(**data)

    def to_dict(self) -> dict:
        """Plain, JSON-ready values (paths as text) — what goes into ``df.attrs``."""
        out: dict[str, Any] = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if isinstance(value, Path):
                value = str(value)
            elif isinstance(value, tuple):
                value = list(value)
            out[f.name] = value
        return out

    def replace(self, **changes):
        """A copy with some fields changed (the objects themselves are frozen)."""
        return replace(self, **changes)

    def __repr__(self) -> str:
        shown = ', '.join(f'{f.name}={getattr(self, f.name)!r}' for f in fields(self)
                          if getattr(self, f.name) != f.default)
        return f'{type(self).__name__}({shown})'


@dataclass(frozen=True, kw_only=True, repr=False)
class QC(_Options):
    """How the data is judged.

    Parameters
    ----------
    config : dict or Path or str, optional
        A QC configuration document (thresholds, whitelists, severities and
        outlier windows per instrument and station).
    severity : dict, optional
        ``{rule name: 'error' | 'warning'}`` — reclassify rules for this read.
        Wins over ``config``.
    ignored_status : list, optional
        Statuses not to count as ``Status Error``, in the instrument's own form
        (text tokens, numeric codes, error bits or bit masks). Wins over
        ``config``.
    outliers : list of [start, end], optional
        Windows to blank, on top of ``outlier.json`` and ``config``.
    drop_outlier_dates : bool, default False
        Drop stray timestamps far outside the bulk of the data instead of only
        warning about them.
    report_freq : str, optional
        Also report the rates per period of this length (``'MS'``, ``'W'``…).
    """
    config: dict | Path | str | None = None
    severity: dict | None = None
    ignored_status: list | tuple | None = None
    outliers: list | tuple | None = None
    drop_outlier_dates: bool = False
    report_freq: str | None = None

    def __post_init__(self) -> None:
        for rule, level in (self.severity or {}).items():
            if level not in ('error', 'warning'):
                raise ValueError(f"QC(severity=...): {rule!r} must be 'error' or 'warning'; got {level!r}")
        for window in self.outliers or ():
            if not isinstance(window, (list, tuple)) or len(window) != 2:
                raise ValueError(f"QC(outliers=...): each entry must be [start, end]; got {window!r}")
        if self.report_freq is not None:
            from pandas import Grouper
            try:
                Grouper(freq=self.report_freq)
            except (ValueError, TypeError):
                raise ValueError(f"QC(report_freq=...): {self.report_freq!r} is not a frequency "
                                 f"(use e.g. 'W', 'MS', 'QS', 'YS')") from None

    @classmethod
    def coerce(cls, value) -> 'QC | None':
        """``True`` → defaults, ``False`` → ``None`` (no QC), a path or a dict → that config."""
        if value is False:
            return None
        if value is True or value is None:
            return cls()
        if isinstance(value, cls):
            return value
        if isinstance(value, (str, Path)):
            return cls(config=value)
        if isinstance(value, dict):
            # A dict of QC's own fields builds one; anything else is a config document.
            if value and set(value) <= {f.name for f in fields(cls)}:
                return cls.from_dict(value)
            return cls(config=value)
        raise TypeError(f"qc= takes True/False, a QC, a config path or a dict; got {type(value).__name__}")


@dataclass(frozen=True, kw_only=True, repr=False)
class Output(_Options):
    """Which files are written, and where.

    Parameters
    ----------
    dir : Path or str, optional
        Folder for the products. Default: ``{instrument}_outputs/`` inside the
        data folder.
    prefix : str, optional
        File-name stem. Default: ``output_{instrument}``.
    split : {'none', 'month', 'year'}, default 'none'
        One file per product, or one per month / year (``{stem}_YYYY-MM.csv``).
        A file whose content did not change is not rewritten.
    files : tuple of str, optional
        Which products to write, out of ``'main'`` (the output CSV),
        ``'report'`` (``report.json``), ``'intermediate'`` (the native-resolution
        ``_read_*_raw.csv`` / ``_read_*_qc.csv``) and, for SMPS / APS,
        ``'surface'``, ``'volume'``, ``'stats'``. Their main CSV is the number
        distribution (``{prefix}_dNdlogDp.csv``), which ``'number'`` also
        names. Default: ``'main'``, ``'report'`` and ``'stats'``; the
        intermediate CSVs and the surface / volume distributions (derived from
        number) are written when named, and ``'all'`` writes everything.
    """
    dir: Path | str | None = None
    prefix: str | None = None
    split: str = 'none'
    files: tuple | None = None

    def __post_init__(self) -> None:
        if self.split not in ('none', 'month', 'year'):
            raise ValueError(f"Output(split=...) must be 'none', 'month' or 'year'; got {self.split!r}")
        if self.files is not None:
            files = (self.files,) if isinstance(self.files, str) else tuple(self.files)
            if 'all' in files:                       # every product, the off-by-default ones too
                files = tuple(dict.fromkeys(n for f in files for n in (OUTPUT_FILES if f == 'all' else (f,))))
            object.__setattr__(self, 'files', _names(files, 'Output(files=...)', OUTPUT_FILES))

    def wants(self, name: str) -> bool:
        """Whether the product ``name`` is to be written."""
        if self.files is None:
            return name not in _OFF_BY_DEFAULT
        return name in self.files

    @property
    def size_dist_files(self) -> tuple:
        """The size-distribution products to write."""
        return tuple(n for n in _SIZE_DIST_FILES if self.wants(n))

    @classmethod
    def coerce(cls, value) -> 'Output':
        """``None`` / ``True`` → defaults, ``False`` → write nothing, a path → that folder."""
        if value is None or value is True:
            return cls()
        if value is False:
            return cls(files=())
        if isinstance(value, cls):
            return value
        if isinstance(value, (str, Path)):
            return cls(dir=value)
        if isinstance(value, dict):
            return cls.from_dict(value)
        raise TypeError(f"output= takes an Output, a folder, a dict or False; got {type(value).__name__}")


@dataclass(frozen=True, kw_only=True, repr=False)
class Cache(_Options):
    """What is reused from an earlier read.

    Parameters
    ----------
    mode : {'reuse', 'rebuild', 'incremental', 'append'}, default 'reuse'
        ``'reuse'`` loads the parsed pickle next to the outputs when there is a
        current one. ``'rebuild'`` parses every raw file again.
        ``'incremental'`` parses only the files that are new or changed since
        the last run (needs ``dir``) — same result as ``'rebuild'``.
        ``'append'`` parses the new files and extends the pickle.
    dir : Path or str, optional
        Root of the per-file parse cache used by ``'incremental'``. A local
        scratch path; entries are pickles.
    workers : int, default 1
        Threads for parsing raw files (4 suits network or synced folders). The
        result does not depend on it.
    keep_pkl : bool, default True
        Write the parsed pickle that ``'reuse'`` loads next time.
    """
    mode: str = 'reuse'
    dir: Path | str | None = None
    workers: int = 1
    keep_pkl: bool = True

    def __post_init__(self) -> None:
        if self.mode not in CACHE_MODES:
            raise ValueError(f"Cache(mode=...) must be one of {list(CACHE_MODES)}; got {self.mode!r}")
        if not isinstance(self.workers, int) or isinstance(self.workers, bool) or self.workers < 1:
            raise ValueError(f"Cache(workers=...) must be a positive integer; got {self.workers!r}")

    @classmethod
    def coerce(cls, value) -> 'Cache':
        """``None`` → defaults, a mode name → that mode, ``False`` → rebuild and keep nothing."""
        if value is None or value is True:
            return cls()
        if value is False:
            return cls(mode='rebuild', keep_pkl=False)
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            return cls(mode=value)
        if isinstance(value, dict):
            return cls.from_dict(value)
        raise TypeError(f"cache= takes a Cache, a mode name, a dict or False; got {type(value).__name__}")


@dataclass(frozen=True, kw_only=True, repr=False)
class Log(_Options):
    """What is printed, and what the log file keeps.

    The two are separate: the console is the progress bar and the summary of
    a read, the log file (``{instrument}.log`` next to the outputs) is the
    record of it. ``Log(console=False, level='ERROR')`` prints nothing and
    keeps only errors.

    Parameters
    ----------
    console : bool, default True
        Print the header, the progress bar and the end-of-read summary.
    level : {'DEBUG', 'INFO', 'WARNING', 'ERROR'}, default 'INFO'
        Lowest level written to the log file. Case-insensitive.
    """
    console: bool = True
    level: str = 'INFO'

    def __post_init__(self) -> None:
        if not isinstance(self.console, bool):
            raise ValueError(f"Log(console=...) must be True or False; got {self.console!r}")
        level = self.level.upper() if isinstance(self.level, str) else self.level
        if level not in LOG_LEVELS:
            raise ValueError(f"Log(level=...) must be one of {list(LOG_LEVELS)}; got {self.level!r}")
        object.__setattr__(self, 'level', level)

    @classmethod
    def coerce(cls, value) -> 'Log':
        """``None`` / ``True`` → defaults, ``False`` → no console, a level name → that level."""
        if value is None or value is True:
            return cls()
        if value is False:
            return cls(console=False)
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            return cls(level=value)
        if isinstance(value, dict):
            return cls.from_dict(value)
        raise TypeError(f"log= takes a Log, a level name, a dict or False; got {type(value).__name__}")


def include_names(value) -> tuple:
    """Validate ``include=``: what to append to the returned frame."""
    if value is None or value is False:
        return ()
    return _names(value, 'include=', INCLUDE_CHOICES)


# ---- one resolution for every entry point ------------------------------------

class _Unset:
    """Default of a deprecated argument: tells "not passed" from any real value."""

    def __repr__(self) -> str:
        return '<deprecated>'


UNSET: Any = _Unset()

# The flat keywords the option objects replace, by what replaces them.
_CACHE_FLAT = ('reset', 'cache_dir', 'parse_workers', 'save_pkl')
_OUTPUT_FLAT = ('output_dir', 'output_prefix', 'output_split', 'save_csv', 'save_intermediate_csv',
                'save_report', 'size_dist_outputs')
_QC_FLAT = ('qc_config', 'flag_severity', 'ignored_status_errors', 'drop_outlier_dates')
_INCLUDE_FLAT = {'keep_qc_flag': 'qc', 'append_stats': 'stats'}
# Gone without a replacement: the APS diagnostics are instrument state, read at
# native resolution from the raw frame (`qc=False`), not an averaged product.
_DIAGNOSTICS_GONE = ("the APS diagnostics (Event 1-4, laser, flows, pressure) are no longer averaged into "
                     "a product; read them at native resolution with RawDataReader('APS', path, qc=False)")
_LOG_FLAT = ('quiet', 'log_level')
_INSTRUMENT_FLAT = ('size_range', 'raw_freq', 'cpc_model', 'cpc_max_conc', 'min_total_conc', 'max_total_conc')
_RESET_TO_MODE = {False: 'reuse', True: 'rebuild', 'incremental': 'incremental', 'append': 'append'}


@dataclass(frozen=True)
class Resolved:
    """The options of one read, whichever way they were spelt."""
    qc: QC | None
    output: Output
    cache: Cache
    include: tuple
    instrument_options: dict
    log: Log = Log()
    #: (old names, the new spelling) for each deprecated group that was used
    replaced: tuple = ()
    #: keywords nothing recognises — carried along unchecked for now
    unknown: tuple = ()
    #: old spellings that are accepted and ignored, each with what to do instead
    ignored: tuple = ()

    def deprecation_message(self) -> str | None:
        parts = []
        if self.replaced:
            parts.append(', '.join(n for names, _ in self.replaced for n in names)
                         + " will be removed in the next major version. Write this call as: "
                         + ', '.join(new for _, new in self.replaced))
        parts.extend(f"{name} is ignored: {why}" for name, why in self.ignored)
        return "RawDataReader: " + '. '.join(parts) if parts else None

    def to_dict(self) -> dict:
        qc = None
        if self.qc is not None:
            qc = self.qc.to_dict()
            if isinstance(qc['config'], dict):        # the applied config is in attrs['qc_config']
                qc['config'] = '<dict>'
        return {'qc': qc, 'output': self.output.to_dict(), 'cache': self.cache.to_dict(),
                'include': list(self.include), 'log': self.log.to_dict(),
                'instrument_options': {k: (list(v) if isinstance(v, tuple) else v)
                                       for k, v in self.instrument_options.items()}}


def _is_frequency(text: str) -> bool:
    from pandas import Grouper
    try:
        Grouper(freq=text)
    except (ValueError, TypeError):
        return False
    return True


def resolve_options(instrument: str, *, qc=True, output=None, cache=None, include=None,
                    instrument_options=None, log=None, flat: dict | None = None) -> Resolved:
    """Turn either spelling of a call into option objects.

    ``flat`` holds the deprecated keywords that were actually passed (and any
    keyword nobody recognises). Each group is resolved from the new argument or
    from its flat keywords; giving both is a ``TypeError``.
    """
    flat = dict(flat or {})
    replaced: list = []
    ignored: list = []
    if flat.pop('append_diagnostics', False):
        ignored.append(('append_diagnostics', _DIAGNOSTICS_GONE))

    def take(names) -> dict:
        return {name: flat.pop(name) for name in names if name in flat}

    def exclusive(new_name: str, new_value, old: dict) -> None:
        if new_value is not None and old:
            raise TypeError(f"RawDataReader: pass either {new_name}= or the deprecated "
                            f"{', '.join(old)}; not both")

    # ---- cache ---------------------------------------------------------------
    old = take(_CACHE_FLAT)
    exclusive('cache', cache, old)
    if old:
        cache_opts = Cache(mode=_RESET_TO_MODE.get(old.get('reset', False), 'reuse'),
                           dir=old.get('cache_dir'), workers=old.get('parse_workers') or 1,
                           keep_pkl=bool(old.get('save_pkl', True)))
        replaced.append((list(old), f'cache={cache_opts!r}'))
    else:
        cache_opts = Cache.coerce(cache)

    # ---- output --------------------------------------------------------------
    old = take(_OUTPUT_FLAT)
    exclusive('output', output, old)
    if old:
        files = None
        if {'save_csv', 'save_intermediate_csv', 'save_report', 'size_dist_outputs'} & set(old):
            chosen = old.get('size_dist_outputs')
            if chosen is not None and 'diagnostics' in ((chosen,) if isinstance(chosen, str) else chosen):
                chosen = tuple(n for n in ((chosen,) if isinstance(chosen, str) else chosen)
                               if n != 'diagnostics')
                ignored.append(("size_dist_outputs 'diagnostics'", _DIAGNOSTICS_GONE))
            sidecars = set(tuple(n for n in _SIZE_DIST_FILES if n not in _OFF_BY_DEFAULT) if chosen is None
                           else _names(chosen, 'size_dist_outputs', _SIZE_DIST_FILES))
            # Sidecars exist only for the size-distribution readers: leave them
            # out of the spelling suggested to everyone else.
            if 'size_dist_outputs' not in old and instrument not in ('SMPS', 'APS'):
                sidecars = set()
            switches = {'main': old.get('save_csv', True), 'report': old.get('save_report', True),
                        'intermediate': old.get('save_intermediate_csv', False)}
            files = tuple(n for n in OUTPUT_FILES if switches.get(n, n in sidecars))
        output_opts = Output(dir=old.get('output_dir'), prefix=old.get('output_prefix'),
                             split=old.get('output_split') or 'none', files=files)
        replaced.append((list(old), f'output={output_opts!r}'))
    else:
        output_opts = Output.coerce(output)

    # ---- qc ------------------------------------------------------------------
    old = take(_QC_FLAT)
    legacy_freq = qc if isinstance(qc, str) and _is_frequency(qc) else None
    if legacy_freq is not None:
        old['qc'] = qc
    elif not isinstance(qc, bool) and old:
        raise TypeError(f"RawDataReader: pass either qc=QC(...) or the deprecated {', '.join(old)}; not both")
    if old:
        qc_opts: QC | None = QC(
            config=old.get('qc_config'), severity=old.get('flag_severity'),
            ignored_status=old.get('ignored_status_errors'),
            drop_outlier_dates=bool(old.get('drop_outlier_dates', False)), report_freq=legacy_freq,
        ) if qc is not False else None
        replaced.append((list(old), f'qc={qc_opts!r}'))
    else:
        qc_opts = QC.coerce(qc)

    # ---- include -------------------------------------------------------------
    old = take(_INCLUDE_FLAT)
    exclusive('include', include, old)
    if old:
        included = tuple(_INCLUDE_FLAT[k] for k, v in old.items() if v)
        replaced.append((list(old), f'include={included!r}'))
    else:
        included = include_names(include)

    # ---- log -----------------------------------------------------------------
    old = take(_LOG_FLAT)
    exclusive('log', log, old)
    if old:
        log_opts = Log(console=not old.get('quiet', False), level=old.get('log_level') or 'INFO')
        replaced.append((list(old), f'log={log_opts!r}'))
    else:
        log_opts = Log.coerce(log)

    # ---- instrument options --------------------------------------------------
    old = take(_INSTRUMENT_FLAT)
    exclusive('instrument_options', instrument_options, old)
    inst_opts = {k: v for k, v in (old or instrument_options or {}).items() if v is not None}
    if old:
        replaced.append((list(old), f'instrument_options={inst_opts!r}'))

    return Resolved(qc=qc_opts, output=output_opts, cache=cache_opts, include=included,
                    instrument_options=inst_opts, log=log_opts, replaced=tuple(replaced),
                    unknown=tuple(flat.items()),
                    ignored=tuple(ignored))
