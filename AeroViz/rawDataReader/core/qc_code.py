"""The QC columns of the output product: ``QC_Code`` and ``QC_Valid``.

The public output is a table of numbers in which a NaN can mean two different
things — the instrument recorded nothing, or it recorded something and a QC rule
rejected it. Two numeric columns next to the data tell them apart without
putting text in a frame people do arithmetic on:

``QC_Code``
    A bit mask of what happened in the row, on one table shared by every
    instrument (`QC_CODES`). ``0`` is Valid; ``1`` is No Data; ``6`` is Status
    Error (2) + Invalid Value (4). Each reader's rule belongs to one category
    (`RULE_CATEGORY`) — the code says *which kind* of problem, and
    ``df.attrs['qc_rules']`` names the exact rule.
``QC_Valid``
    The share of the row's native readings that hold a kept value, 0–1.

Averaged output covers many native rows per period: ``QC_Code`` is then the OR
of theirs ("this happened at some point in the period") and ``QC_Valid`` says
how much of the period survived, which the mask alone cannot.

The bit values are a published contract: a file written today must decode the
same way in ten years. Never renumber or reuse one — a new kind of problem
takes one of the reserved bits (12–15).
"""
from __future__ import annotations

from functools import reduce
from operator import or_

import numpy as np
import pandas as pd

CODE_COLUMN = 'QC_Code'
VALID_COLUMN = 'QC_Valid'
QC_COLUMNS = (CODE_COLUMN, VALID_COLUMN)

VALID = 'Valid'
NO_DATA = 'No Data'
SEPARATOR = ', '

QC_CODES: dict[str, int] = {
    NO_DATA: 1,              # nothing recorded: gap, outage, padding to the requested range
    'Status Error': 2,       # the instrument reported a fault itself
    'Invalid Value': 4,      # physically impossible or out of the plausible range
    'Above Range': 8,        # above the instrument's measurement range
    'Below Detection': 16,   # under the detection limit / uncertainty too large
    'Spike': 32,             # sudden jump or excessive noise
    'Inconsistent': 64,      # the row's quantities contradict each other
    'Incomplete': 128,       # the record itself is partial (missing main field, cut scan)
    'Insufficient': 256,     # too few readings in the hour
    'Diagnostic': 512,       # a diagnostic is off although the status is clean
    'Calibration': 1024,     # calibration / maintenance mode
    'Operator Outage': 2048,  # a window the operator declared bad (outlier.json / qc_config)
}

CODE_DESCRIPTIONS: dict[str, str] = {
    VALID: 'no rule fired',
    NO_DATA: 'nothing was recorded (gap, outage, padding); QC removed nothing',
    'Status Error': 'the instrument reported a fault',
    'Invalid Value': 'value is physically impossible or outside the plausible range',
    'Above Range': "above the instrument's measurement range",
    'Below Detection': 'below the detection limit, or uncertainty too large',
    'Spike': 'sudden jump or excessive noise',
    'Inconsistent': 'quantities of the same row contradict each other',
    'Incomplete': 'the record is partial (missing main field, truncated scan)',
    'Insufficient': 'too few readings in the hour',
    'Diagnostic': 'an instrument diagnostic is off while the status is clean',
    'Calibration': 'calibration or maintenance mode',
    'Operator Outage': 'a window the operator declared bad',
}

# Which category each reader rule reports under. Every rule a reader can raise
# must be listed (tests/test_readers/test_qc_code.py scans the readers).
RULE_CATEGORY: dict[str, str] = {
    NO_DATA: NO_DATA,
    'Status Error': 'Status Error',
    'Instrument Error': 'Status Error',
    'Invalid BC': 'Invalid Value',
    'Invalid Number Conc': 'Invalid Value',
    'Invalid Scat Value': 'Invalid Value',
    'Invalid Conc': 'Invalid Value',
    'Invalid Carbon': 'Invalid Value',
    'Invalid Value': 'Invalid Value',
    'Non-positive': 'Invalid Value',
    'No Output': 'Invalid Value',
    'Below Hourly Limit': 'Below Detection',
    'Negative': 'Invalid Value',
    'Negative Conc': 'Invalid Value',
    'Above MR': 'Above Range',
    'CPC Over-range': 'Above Range',
    'Upscale Warning': 'Above Range',
    'Below MDL': 'Below Detection',
    'High Uncertainty': 'Below Detection',
    'Spike': 'Spike',
    'High Noise': 'Spike',
    'Held Step': 'Spike',
    'Invalid AAE': 'Inconsistent',
    'Invalid Scat Rel': 'Inconsistent',
    'NV > Total': 'Inconsistent',
    'Hourly NV > Total': 'Inconsistent',
    'Ion Balance': 'Inconsistent',
    'Mass Closure': 'Inconsistent',
    'Missing Main': 'Incomplete',
    'Missing OC': 'Incomplete',
    'Truncated Scan': 'Incomplete',
    'Impactor Cutoff': 'Incomplete',
    'Insufficient': 'Insufficient',
    'Short Sampling': 'Insufficient',
    'Event 4 High': 'Diagnostic',
    'DMA Water Ingress': 'Diagnostic',
    'Internal Std Drift': 'Diagnostic',
    'Tape Error': 'Diagnostic',
    'Calibration Mode': 'Calibration',
}

# A rule nobody classified (a reader written outside this package): report it
# as a diagnostic rather than refuse to write the output.
FALLBACK_CATEGORY = 'Diagnostic'


def rule_category(name: str) -> str | None:
    """The category a rule reports under; ``None`` for ``Valid`` and the totals."""
    if name in (VALID, 'Usable'):
        return None
    return RULE_CATEGORY.get(name, FALLBACK_CATEGORY)


def rule_code(name: str) -> int:
    """The bit a rule sets in ``QC_Code`` (0 for ``Valid``)."""
    category = rule_category(name)
    return QC_CODES[category] if category else 0


def native_code(flag: pd.Series | None, has_values: pd.Series,
                outage: pd.Series | None = None) -> pd.Series | None:
    """One code per native row.

    ``has_values`` is taken *before* the verdict is applied, so a row QC is
    about to blank still counts as having had values. A row with none is
    ``No Data`` whatever was flagged against it — a rule that fires on an empty
    row deleted nothing — except inside an operator's window, which removed
    whatever was there.
    """
    if flag is None:
        return None
    flag = flag.where(flag.notna(), VALID).astype(object)
    table = {text: reduce(or_, (rule_code(name) for name in text.split(SEPARATOR)), 0)
             for text in flag.unique()}
    code = flag.map(table).astype('int64')
    code = code.where(has_values, QC_CODES[NO_DATA])
    if outage is not None and outage.any():
        code = code.where(~outage.reindex(code.index, fill_value=False), QC_CODES['Operator Outage'])
    return code


def output_qc(code: pd.Series | None, valid: pd.Series, index: pd.Index,
              mean_freq: str | None) -> pd.DataFrame | None:
    """``QC_Code`` / ``QC_Valid`` on the output index.

    Averaging ORs the codes of the period's native rows and takes the mean of
    their validity. A period with no native row at all is ``No Data``.
    """
    if code is None:
        return None

    if mean_freq is None or code.empty:
        out = pd.DataFrame({CODE_COLUMN: code, VALID_COLUMN: valid.astype(float)}).reindex(index)
    else:
        present = [bit for bit in QC_CODES.values() if (code.to_numpy() & bit).any()]
        bits = pd.DataFrame({bit: (code.to_numpy() & bit) > 0 for bit in present},
                            index=code.index, dtype='int8')
        fired = bits.resample(mean_freq).max().reindex(index)
        merged = pd.Series(0, index=index, dtype='int64')
        for bit in present:
            merged |= fired[bit].fillna(0).astype('int64') * bit
        seen = code.resample(mean_freq).size().reindex(index).fillna(0) > 0
        out = pd.DataFrame({
            CODE_COLUMN: merged.where(seen),
            VALID_COLUMN: valid.astype(float).resample(mean_freq).mean().reindex(index),
        })

    out[CODE_COLUMN] = out[CODE_COLUMN].fillna(QC_CODES[NO_DATA]).astype('int64')
    out[VALID_COLUMN] = out[VALID_COLUMN].fillna(0.0).round(4)
    return out


def decode_qc(code):
    """Spell a ``QC_Code`` out: ``6`` → ``'Status Error, Invalid Value'``.

    Accepts one integer or a Series / array of them (a Series comes back as a
    Series on the same index). ``0`` is ``'Valid'``. Bits outside the table are
    reported as ``'Bit <n>'`` rather than dropped.

    >>> decode_qc(0), decode_qc(1), decode_qc(6)
    ('Valid', 'No Data', 'Status Error, Invalid Value')
    """
    def one(value) -> str:
        if pd.isna(value):
            return ''
        value = int(value)
        if value == 0:
            return VALID
        names = [name for name, bit in QC_CODES.items() if value & bit]
        rest = value & ~sum(QC_CODES.values())
        names += [f'Bit {n}' for n in range(rest.bit_length()) if rest >> n & 1]
        return SEPARATOR.join(names)

    if isinstance(code, pd.Series):
        return code.map({v: one(v) for v in code.unique()})
    if isinstance(code, (np.ndarray, list, tuple, pd.Index)):
        return [one(v) for v in code]
    return one(code)


def qc_code_table() -> list[dict]:
    """The code table as rows (``code``, ``name``, ``description``) for ``df.attrs``."""
    rows = [{'code': 0, 'name': VALID, 'description': CODE_DESCRIPTIONS[VALID]}]
    rows += [{'code': bit, 'name': name, 'description': CODE_DESCRIPTIONS[name]}
             for name, bit in QC_CODES.items()]
    return rows
