# Aethalometer Model (BC Source Apportionment)

The Aethalometer model splits light absorption, and with it equivalent black carbon (eBC), into a fossil-fuel part and a wood-burning part. It uses one fact: smoke from wood burning absorbs relatively more at short wavelengths than soot from engines does.

It is implemented as [`bc_source_apportionment`](../api/DataProcess/Optical.md).

## The Two-Source Assumption

Absorption at any wavelength is taken to be the sum of exactly two sources:

$$b_{abs}(\lambda) = b_{abs,ff}(\lambda) + b_{abs,wb}(\lambda)$$

and each source follows a power law with its own fixed absorption Ångström exponent $\alpha$:

$$\frac{b_{abs,ff}(\lambda_1)}{b_{abs,ff}(\lambda_2)} = \left(\frac{\lambda_1}{\lambda_2}\right)^{-\alpha_{ff}}
\qquad
\frac{b_{abs,wb}(\lambda_1)}{b_{abs,wb}(\lambda_2)} = \left(\frac{\lambda_1}{\lambda_2}\right)^{-\alpha_{wb}}$$

With measurements at a short wavelength $\lambda_1$ and a long one $\lambda_2$, these are two equations in two unknowns:

$$b_{abs,wb}(\lambda_2) = \frac{b_{abs}(\lambda_1) - b_{abs}(\lambda_2)\,(\lambda_1/\lambda_2)^{-\alpha_{ff}}}{(\lambda_1/\lambda_2)^{-\alpha_{wb}} - (\lambda_1/\lambda_2)^{-\alpha_{ff}}}$$

$$b_{abs,ff}(\lambda_2) = b_{abs}(\lambda_2) - b_{abs,wb}(\lambda_2)$$

The wood-burning share and the eBC of each source follow:

$$BB = 100 \times \frac{b_{abs,wb}(\lambda_2)}{b_{abs}(\lambda_2)}
\qquad
eBC_{wb} = \frac{BB}{100}\, eBC
\qquad
eBC_{ff} = eBC - eBC_{wb}$$

## Choice of Parameters

| Setting | $\lambda_1$ / $\lambda_2$ | $\alpha_{ff}$ | $\alpha_{wb}$ | Source |
|---------|--------------------------|---------------|---------------|--------|
| Default | 470 / 950 nm | 1.0 | 2.0 | Sandradewi et al. (2008); AE33 firmware (Drinovec et al., 2015) |
| Radiocarbon-constrained | 470 / 950 nm | 0.90 | 1.68 | Zotter et al. (2017) |

The answer is sensitive to both exponents. Moving from the default pair to the Zotter pair raises BB by more than ten percentage points on the same data, so a reported share is only meaningful together with the exponents used. They depend on fuel, combustion conditions and aging, and are best constrained locally (for example against levoglucosan or radiocarbon).

## Reading the Result

- **Values below 0 % or above 100 %** occur whenever the measured spectrum is flatter than $\alpha_{ff}$ or steeper than $\alpha_{wb}$. The instrument pins these at 0 and 100. `bc_source_apportionment` keeps them by default, and counts them in `attrs`, because a large number of out-of-range rows says the chosen exponents do not fit the site; pass `clip=True` to get the instrument's behaviour.
- **"Wood burning" means everything with a steep spectrum.** Coal combustion, secondary brown carbon and mineral dust all absorb more at short wavelengths and are assigned to the wood-burning part.
- **Low absorption is noisy.** The share is a ratio; near the detection limit it swings widely. Average the absorption first, then apportion.

## Relation to Brown-Carbon Separation

[`brown_carbon`](../api/DataProcess/Optical.md) answers a different question. It assumes all absorption at 880 nm is black carbon, extrapolates that to shorter wavelengths with one exponent, and calls the excess brown carbon: a split by *absorbing material*, wavelength by wavelength. The Aethalometer model is a split by *emission source*, reported at one wavelength, in which the wood-burning part contains both black and brown carbon.

## References

1. Sandradewi, J., et al. (2008). Using aerosol light absorption measurements for the quantitative determination of wood burning and traffic emission contributions to particulate matter. *Environmental Science & Technology*, 42, 3316–3323.
2. Zotter, P., et al. (2017). Evaluation of the absorption Ångström exponents for traffic and wood burning in the Aethalometer-based source apportionment using radiocarbon measurements of ambient aerosol. *Atmospheric Chemistry and Physics*, 17, 4229–4249.
3. Drinovec, L., et al. (2015). The "dual-spot" Aethalometer: an improved measurement of aerosol black carbon with real-time loading compensation. *Atmospheric Measurement Techniques*, 8, 1965–1979.
