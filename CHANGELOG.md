# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.3.0] - 2026-12-24

**LSI values drop. Chemical doses don't change.** LSI used to read too high, most of all in salt water, so
water that looked balanced can now show as corrosive. The water itself hasn't changed. CSI is unchanged with
default settings.

| TDS or salt | LSI is lower by |
|-------------|-----------------|
| 500 ppm or less | 0 |
| 1000 ppm (the default) | 0.10 |
| 3200 ppm | 0.27 |
| 5000 ppm | 0.33 |

Above pH 7.8, a corrected CYA factor offsets part of this drop. If CYA makes up most of the alkalinity, LSI can
even rise.

### Changed

- **LSI now accounts for dissolved solids** ([#21]). It always subtracted 12.1, which is for about 500 ppm TDS.
- A `WaterChemistry` with more salt than TDS uses the salt level for LSI, because salt is part of TDS. If you
  pass values one by one, include salt in `tds`.
- **`update_config` and `set_config` now change results** ([#20]). Until now, no calculation read the
  configuration. CSI, LSI, their factors, pool volume and unit conversions use it. If your code already
  sets values, they now take effect. A configuration saved as JSON by an older version still has the old
  tables; remove `temperature_factors` and `cya_correction_factors` from the file to get the new ones.
- **If you raised `lsi_constant` to allow for salt or TDS, set it back to 12.1.** TDS is now added automatically,
  so it would be counted twice.
- The configuration rejects unknown names, NaN or infinite values, empty tables and zero divisors. A rejected
  change leaves it as it was. `set_config(None)` no longer resets it; use `reset_config()`.

Chemical doses don't use the configuration, but changing `gallons_to_liters` or `cubic_feet_to_gallons`
changes the volumes you convert for them.

### Fixed

- Predictions raise TDS by the salt added, so the LSI of the predicted water includes it ([#25]).
- LSI's CYA correction uses the published factor 0.36 at pH 8.0 instead of 0.38, and 0.37 from pH 8.2 ([#26]).
  Above pH 7.8, LSI rises by less than 0.01 at 80 ppm TA and 50 ppm CYA. It rises more when CYA makes up most
  of the alkalinity. The factor at pH 7.0 stays at 0.22, because published tables disagree there.
- The default temperature table in the configuration has 46°F for factor 0.2 instead of 45°F. LSI already
  used 46°F, so its results don't change.
- `calculate_lsi` raises `ValidationError` when `tds` is negative, NaN or infinite.

### Documentation

- LSI reads about 0.1-0.2 lower than CSI in cold water. Use CSI there.

[#20]: https://github.com/joyfulhouse/pypoolchem/issues/20
[#21]: https://github.com/joyfulhouse/pypoolchem/issues/21
[#25]: https://github.com/joyfulhouse/pypoolchem/issues/25
[#26]: https://github.com/joyfulhouse/pypoolchem/issues/26

## [0.2.1] - 2026-12-23

### Fixed

- **A faulty pH reading no longer produces a dose.** Many sensors read 0.0 when the pump is off, and
  `calculate_ph_dose` turned that into thousands of ounces of soda ash. pH doses, CSI, LSI and predictions
  now raise `ValidationError` when a pH is outside 6-9, the range PoolMath accepts for CSI.
- CSI and LSI also raise `ValidationError` for negative, NaN or infinite readings and for temperatures
  outside 32-120°F. `calculate_water_replacement` and predictions do the same for negative, NaN or infinite
  values.

A reading of 0 for chlorine, alkalinity, calcium, CYA, salt or borates is still accepted, because it can be
real. If your sensor reads 0 when the pump is off, skip those readings in your own code.

### Documentation

- pH doses don't take CYA into account. Acid doses run high without CYA and low with a lot of it. Soda ash
  doses are usually too small when pH starts below about 7.

## [0.2.0] - 2026-12-23

**Upgrade recommended for everyone.** Version 0.1.x returned wrong amounts for several
chemicals. The dosing formulas now match the [PoolMath web calculator](https://www.troublefreepool.com/calc.html)
they were based on, and were checked separately against basic chemistry. Expect most acid, soda ash,
borax and chlorine doses to change. Always retest your water before and after adding chemicals.

### Fixed

- **pH doses were about 60 times too small.** The formula used water temperature where it needs pH.
  Lowering 15,000 gallons from pH 7.8 to 7.5 at TA 80 now gives 11.9 fl oz of 31.45% muriatic acid
  instead of 0.2 fl oz. `temperature_f` is still accepted but has no effect.
- **Acid was suggested when pH was already too low.** If the chosen chemical would move pH away from
  the target, the dose is now 0 with a note explaining why.
- **Liquid chlorine doses were 18-22% too small.** 12.5% chlorine now gives 46.0 fl oz instead of 36.0
  to raise 15,000 gallons by 3 ppm.
- **Cal-hypo 65% and 73% doses were 11% too small.**
- **Boric acid no longer asks for muriatic acid**, which it doesn't need. Borax and tetraborate, which do
  need it, now show the right amount.
- **Volumes in cups were 8 times too large** because fluid ounces were labelled as cups. The conversions
  for borax and boric acid were also wrong. Trichlor and tetraborate no longer have a volume, because
  there is no reliable figure for them.
- **pH predictions were wrong.** `predict_effect` showed acid raising pH, and all pH changes were about
  100 times too small. pH is now predicted from the carbonate, CYA and borate chemistry, and
  `predict_multiple_effects` gives the same result in any order. Salt, calcium and
  alkalinity side effects were also corrected for several chemicals.
- **LSI was 0.4 too high**, so corrosive water could look balanced. The calcium factor is now
  `log10(CH) - 0.4`, as in published LSI tables. CSI was not affected.
- **Round pool volume was 27% too large**, which made every dose based on it too large.
- **FC targets were lower than PoolMath's.** At CYA 50 the target range is now 7-8 ppm instead of 6-8. For
  salt water generator pools at CYA 70 it is 6-10 instead of a single value of 5. Minimum and shock levels
  are unchanged.
- Oval pool volume was too small, or even negative, when the length was shorter than the width.
- Dosing and prediction functions raise `ValidationError` for negative or non-numeric (NaN) inputs instead of returning
  a result.
- 20% muriatic acid was labelled 22° Baumé. That is 34.6% acid, which now has the label.
- `calculate_water_replacement` now raises `CalculationError` when the fill water is above the target,
  instead of returning more than 100%.
- `calculate_ph_dose` now raises `CalculationError` for chemicals that don't adjust pH.

### Added

- A note warning to add acid carefully when TA is below 50 ppm.
- `interpret_csi` and `interpret_lsi` can be imported from `pypoolchem`, as the README shows.

## [0.1.1] - 2025-12-02

### Changed

- Relaxed pydantic dependency from `>=2.12.5` to `>=2.10.0` for Home Assistant 2025.11 compatibility

## [0.1.0] - 2025-12-02

### Added

- Initial release of pypoolchem
- **Water Balance Indices**
  - Calcium Saturation Index (CSI) calculation with interpretation
  - Langelier Saturation Index (LSI) calculation with interpretation
  - Carbonate alkalinity correction for CYA and borates
  - Ionic strength calculations
- **Chemical Dosing**
  - Support for 32 different pool chemicals
  - Chlorine: Bleach (6%, 8.25%, 10%, 12.5%), Trichlor, Dichlor, Cal-Hypo (48-73%), Lithium Hypo
  - pH adjustment: Muriatic Acid (various strengths), Dry Acid, Soda Ash, Borax
  - Alkalinity: Baking Soda
  - Calcium: Calcium Chloride (Anhydrous, Dihydrate)
  - Stabilizer: CYA Granular, CYA Liquid
  - Salt: Pool Salt
  - Borates: Borax, Boric Acid, Sodium Tetraborate Pentahydrate
- **Effect Predictions**
  - Predict water chemistry changes before adding chemicals
  - Support for single and multiple chemical additions
- **FC/CYA Relationship**
  - Calculate minimum, target, and shock FC levels based on CYA
  - Support for SWG pools with adjusted recommendations
- **Target Ranges**
  - Pre-configured targets for Traditional, SWG, and Spa pools
  - Parameter range validation helpers
- **Pool Volume Calculator**
  - Support for Rectangular, Oval, Round, Kidney, and Freeform shapes
- **Configuration System**
  - Fully configurable formula constants
  - Global configuration with get/set/update/reset functions
- **Data Models**
  - WaterChemistry: Immutable water chemistry measurements
  - Pool: Pool configuration with volume and type
  - Chemical: Chemical definitions with dosing properties
  - DosingResult: Dosing calculation results with units
  - TargetRanges: Target ranges for water parameters
- **Utilities**
  - Unit conversions (F/C, gallons/liters, oz/grams, etc.)
  - Water replacement calculations for lowering parameters
- Full type hints with mypy strict mode compliance
- PEP 561 py.typed marker for type checker support
- Comprehensive documentation

[Unreleased]: https://github.com/joyfulhouse/pypoolchem/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/joyfulhouse/pypoolchem/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/joyfulhouse/pypoolchem/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/joyfulhouse/pypoolchem/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/joyfulhouse/pypoolchem/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/joyfulhouse/pypoolchem/releases/tag/v0.1.0
