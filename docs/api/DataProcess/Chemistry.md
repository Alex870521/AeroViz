# `AeroViz.chemistry`

Mass reconstruction, component volumes and refractive index, hygroscopic
growth and kappa, gas–particle partitioning and OC/EC splitting. (ISORROPIA II
was removed in 0.7.0 — see [ISORROPIA II](../../guide/isorropia.md).)
Worked examples: [Chemical Analysis](../../guide/chemical_analysis.md);
call-by-call summary: [Post-Processing Functions](../../guide/dataprocess.md#chemistry).
Theory: [Mass Reconstruction](../../theory/mass_reconstruction.md),
[κ-Köhler](../../theory/kappa.md).

## Input

```python
# reconstruct_mass — exactly these seven species, in µg/m³, picked by name
# (any order; other columns are ignored):
df_chem.columns ⊇ ['NH4+', 'SO42-', 'NO3-', 'Fe', 'Na+', 'OC', 'EC']
# OCEC reader output is Thermal_OC / Thermal_EC — rename to OC / EC.
# Xact reports Fe in ng/m³ — divide by 1000.
# A frame of exactly seven differently-named columns is renamed by position
# in the order above; pass nam_lst= to name them explicitly instead.

# partition_ratios — the chemistry frame plus gases and temperature:
gas_columns = ['SO2', 'NO2', 'HNO3', 'NH3']      # ppb or µg/m³
```

## Functions

::: AeroViz.chemistry
