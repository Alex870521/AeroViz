# ISORROPIA II (removed in v0.7.0)

AeroViz up to 0.6.x bundled the ISORROPIA II thermodynamic equilibrium solver
(Fountoukis & Nenes, 2007) as a compiled Fortran extension behind
`isoropia()`, returning aerosol pH, aerosol liquid water content (ALWC) and the
gas–particle split of NH₃/NH₄⁺, HNO₃/NO₃⁻ and HCl/Cl⁻. Building that extension
for every operating system and Python version was the fragile part of each
release, so **from 0.7.0 AeroViz is pure Python and `isoropia()` raises
`NotImplementedError`** pointing here.

You have two ways to keep using it.

## Option 1 — stay on AeroViz 0.6.x for ISORROPIA

The last release line with the solver still installs from PyPI with pre-built
wheels (Linux x86-64, macOS arm64, Windows x86-64; Python 3.10–3.14):

```bash
pip install "AeroViz>=0.6,<0.7"
```

There the call is unchanged — input in µg/m³, RH in %, temperature in °C:

```python
from AeroViz import isoropia

# columns: Na+, SO42-, NH4+, NO3-, Cl-, Ca2+, K+, Mg2+, NH3, HNO3, HCl, RH, temp
result = isoropia(df_ions, df_gas, df_met)
result['output']   # pH, ALWC, NH3, HNO3, HCl, NH4+, NO3-, Cl-
```

If you need both ISORROPIA and a newer AeroViz, keep them in separate virtual
environments and pass the result between them as a CSV.

## Option 2 — run ISORROPIA II yourself

Use any ISORROPIA II build (the Fortran source AeroViz compiled is
`isorropiaII_main_mod.F` from GEOS-Chem 14.3.1; it is also in the AeroViz
source tree at tag `v0.6.1`, under `AeroViz/dataProcess/Chemistry/_isorropia/`).
AeroViz did three things around the solver; do the same and you get the same
numbers.

### 1. Prepare the input

ISORROPIA's forward mode takes the **total** (gas + particle) of each species
as a molar concentration. The conversion AeroViz used, as a stand-alone
function:

```python
import pandas as pd

# g/mol — the values AeroViz 0.6.x used
MW = {'Na+': 22.99, 'SO42-': 96.06, 'NH4+': 18.04, 'NO3-': 62.00, 'Cl-': 35.4,
      'Ca2+': 40.078, 'K+': 39.098, 'Mg2+': 24.305,
      'NH3': 17.03, 'HNO3': 63.01, 'HCl': 36.46}


def isorropia_input(df: pd.DataFrame) -> pd.DataFrame:
    """µg/m³ ions + gases, RH (%), temp (°C)  →  ISORROPIA II forward-mode input.

    Totals are particle + gas in µmol/m³ (multiply by 1e-6 for the mol/m³
    the Fortran ISOROPIA() call takes); RH as a fraction; temperature in K.
    """
    umol = {k: df[k] / mw for k, mw in MW.items()}
    return pd.DataFrame({
        'Na':   umol['Na+'],
        'SO4':  umol['SO42-'],
        'NH3':  umol['NH4+'].fillna(0) + umol['NH3'],    # total ammonia
        'NO3':  umol['HNO3'].fillna(0) + umol['NO3-'],   # total nitrate
        'Cl':   umol['HCl'].fillna(0) + umol['Cl-'],     # total chloride
        'Ca':   umol['Ca2+'],
        'K':    umol['K+'],
        'Mg':   umol['Mg2+'],
        'RH':   df['RH'] / 100,
        'TEMP': df['temp'] + 273.15,
    }).dropna()                                          # ISORROPIA needs all ten
```

### 2. Call the solver

AeroViz used **forward mode, metastable state**: `CNTRL = [0, 1]`, and the
eight totals in mol/m³ (the µmol/m³ above × 10⁻⁶) in the order
Na, SO4, NH3, NO3, Cl, Ca, K, Mg, with RH (fraction) and TEMP (K).

### 3. Post-process the output

From the solver's liquid-phase array (`AERLIQ`, mol/m³) and gas array (`GAS`):

| Output | How AeroViz computed it |
|---|---|
| `ALWC` (µg/m³) | `AERLIQ(H2O) × 18.0153 × 10⁶` |
| `pH` | `−log10( AERLIQ(H+) / (AERLIQ(H2O) × 18.0153 × 10⁻³) )` — [H⁺] in mol per litre of water; **set to NaN when RH is outside 20–95 %** |
| `NH3`, `HNO3`, `HCl` (µg/m³) | `GAS(1..3) × MW × 10⁶`, with MW 17.031, 63.013, 36.461 |
| `NH4+`, `NO3-`, `Cl-` (µg/m³) | `AERLIQ(NH4+ / NO3− / Cl−) × MW × 10⁶`, with MW 18.039, 62.005, 35.453 |

In the 0.6.x Fortran layout those are `AERLIQ` indices 1 (H⁺), 3 (NH₄⁺), 4 (Cl⁻),
7 (NO₃⁻) and 8 (H₂O), and `GAS` indices 1–3 (NH₃, HNO₃, HCl).

### Check your setup against AeroViz 0.6.1

One hour, all inputs in µg/m³ (RH 70 %, 25 °C):

| Na⁺ | SO₄²⁻ | NH₄⁺ | NO₃⁻ | Cl⁻ | Ca²⁺ | K⁺ | Mg²⁺ | NH₃ | HNO₃ | HCl |
|---|---|---|---|---|---|---|---|---|---|---|
| 0.3 | 8.0 | 4.0 | 6.0 | 0.5 | 0.2 | 0.3 | 0.05 | 8.0 | 1.0 | 0.3 |

`isorropia_input` gives (µmol/m³) Na 0.0130, SO4 0.0833, NH3 0.6915,
NO3 0.1126, Cl 0.0224, Ca 0.0050, K 0.0077, Mg 0.0021, RH 0.70, TEMP 298.15,
and AeroViz 0.6.1 returned:

| pH | ALWC | NH3 | HNO3 | HCl | NH4+ | NO3- | Cl- |
|---|---|---|---|---|---|---|---|
| 2.738 | 13.644 | 8.321 | 2.954 | 0.616 | 3.660 | 4.078 | 0.193 |

## What still works in 0.7

Everything that only *consumes* ALWC: `volume_ri(df_volume, df_alwc=…)` and
`growth_factor(df_volume, df_alwc)` take an `ALWC` column (µg/m³) from wherever
you computed it, and `kappa` works on the `gRH` that comes out of them.

## Reference

Fountoukis, C. and Nenes, A.: ISORROPIA II: a computationally efficient
thermodynamic equilibrium model for K⁺–Ca²⁺–Mg²⁺–NH₄⁺–Na⁺–SO₄²⁻–NO₃⁻–Cl⁻–H₂O
aerosols, *Atmos. Chem. Phys.*, 7, 4639–4659, 2007.
