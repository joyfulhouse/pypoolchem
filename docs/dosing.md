# Chemical Dosing

pypoolchem calculates precise chemical doses based on pool volume, current levels, and target levels.

## Basic Dosing Formula

Most chemicals follow this formula:

```
dose_oz = (target - current) * pool_gallons / multiplier
```

Where `multiplier` is specific to each chemical and accounts for concentration and purity.

## Chlorine Dosing

### Liquid Chlorine (Bleach)

```python
from pypoolchem import calculate_chlorine_dose, ChemicalType

result = calculate_chlorine_dose(
    current_fc=2.0,
    target_fc=5.0,
    pool_gallons=15000,
    chemical_type=ChemicalType.BLEACH_12_5,
)

print(f"Add {result.amount:.1f} {result.unit}")
# Add 46.0 fl_oz
```

### Available Chlorine Types

| ChemicalType | Name | Primary Effect | Secondary Effects |
|--------------|------|----------------|-------------------|
| `BLEACH_6` | Bleach 6% | FC | Raises salt |
| `BLEACH_8_25` | Bleach 8.25% | FC | Raises salt |
| `BLEACH_10` | Bleach 10% | FC | Raises salt |
| `BLEACH_12_5` | Bleach 12.5% | FC | Raises salt |
| `TRICHLOR` | Trichlor 90% | FC | Raises CYA, lowers pH |
| `DICHLOR` | Dichlor 56% | FC | Raises CYA, lowers pH |
| `CAL_HYPO_48` | Cal-Hypo 48% | FC | Raises CH |
| `CAL_HYPO_53` | Cal-Hypo 53% | FC | Raises CH |
| `CAL_HYPO_65` | Cal-Hypo 65% | FC | Raises CH |
| `CAL_HYPO_73` | Cal-Hypo 73% | FC | Raises CH |
| `LITHIUM_HYPO` | Lithium Hypochlorite 35% | FC | Raises salt |
| `CHLORINE_GAS` | Chlorine Gas | FC | Lowers pH |

### Chlorine Comparison

For raising FC by 3 ppm in a 15,000 gallon pool:

| Chemical | Amount | Unit | Notes |
|----------|--------|------|-------|
| Bleach 6% | 93.5 | fl_oz | Adds only salt |
| Bleach 12.5% | 46.0 | fl_oz | Most common |
| Trichlor | 6.6 | oz | Also adds CYA |
| Cal-Hypo 73% | 8.3 | oz | Also adds calcium |

## pH Dosing

The dose for a pH change depends on the current and target pH, total alkalinity, and borates. It does
not depend on water temperature; `temperature_f` is accepted but has no effect.

Current and target pH must be between 6 and 9. Anything else raises `pypoolchem.ValidationError`, because it
usually means a faulty reading: many sensors read 0.0 when the pump is off.

The formula, from PoolMath, doesn't take CYA into account. Acid doses are about right for 30 ppm CYA. For
example, for 10,000 gallons from pH 8.0 to 7.6 at TA 60 it gives 6.7 fl oz of 31.45% muriatic acid.
Chemical equilibrium gives about 5.1 fl oz without CYA and 7.6 fl oz with 50 ppm. Without CYA, start with
about three quarters of the acid dose, then retest.

Soda ash doses are usually too small when pH starts below about 7. Retest and repeat instead of adding
extra at once.

### Lowering pH

```python
from pypoolchem import calculate_ph_dose, ChemicalType

result = calculate_ph_dose(
    current_ph=7.8,
    target_ph=7.5,
    pool_gallons=15000,
    total_alkalinity=80,
    borates=0,
)

print(f"Add {result.amount:.1f} {result.unit} of {result.chemical.name}")
# Add 11.9 fl_oz of Muriatic Acid 31.45% (20° Baumé)
```

If the chemical you choose would move pH away from the target (for example acid when pH is already
low), the amount is 0 and `result.notes` explains why. Check `result.notes` even when there is a dose: it
also warns about acid when TA is below 50 ppm.

### Raising pH

```python
result = calculate_ph_dose(
    current_ph=7.2,
    target_ph=7.5,
    pool_gallons=15000,
    total_alkalinity=80,
)

print(f"Add {result.amount:.1f} {result.unit} of {result.chemical.name}")
# Add 22.1 oz of Soda Ash (Sodium Carbonate)
```

### Available pH Adjusters

**Acids (Lower pH):**

| ChemicalType | Name | Notes |
|--------------|------|-------|
| `MURIATIC_ACID_14_5` | Muriatic Acid 14.5% | 10° Baumé |
| `MURIATIC_ACID_15_7` | Muriatic Acid 15.7% | |
| `MURIATIC_ACID_20` | Muriatic Acid 20% | |
| `MURIATIC_ACID_28_3` | Muriatic Acid 28.3% | |
| `MURIATIC_ACID_31_45` | Muriatic Acid 31.45% | 20° Baumé (most common) |
| `MURIATIC_ACID_34_6` | Muriatic Acid 34.6% | 22° Baumé |
| `DRY_ACID` | Sodium Bisulfate | Granular, easier to handle |

**Bases (Raise pH):**

| ChemicalType | Name | Notes |
|--------------|------|-------|
| `SODA_ASH` | Sodium Carbonate | Primary pH increaser |
| `BORAX` | 20 Mule Team Borax | Also raises borates |

### pH Dosing Factors

Higher alkalinity requires more acid/base to change pH:

```python
# Same pH change, different TA levels
low_ta = calculate_ph_dose(7.8, 7.5, 15000, total_alkalinity=60)
high_ta = calculate_ph_dose(7.8, 7.5, 15000, total_alkalinity=120)

print(f"TA 60: {low_ta.amount:.1f} fl_oz")   # 9.4 fl_oz
print(f"TA 120: {high_ta.amount:.1f} fl_oz") # 17.0 fl_oz
```

## Alkalinity Dosing

### Raising Alkalinity

```python
from pypoolchem import calculate_alkalinity_dose

result = calculate_alkalinity_dose(
    current_ta=60,
    target_ta=80,
    pool_gallons=15000,
)

print(f"Add {result.amount:.1f} {result.unit}")
# Add 70.4 oz of baking soda
```

### Lowering Alkalinity

Alkalinity can only be lowered with acid + aeration. The function returns a note explaining this:

```python
result = calculate_alkalinity_dose(
    current_ta=120,
    target_ta=80,
    pool_gallons=15000,
)

print(result.notes)
# "TA is already at or above target. Lower TA with acid + aeration."
```

To lower TA:
1. Add acid to lower pH to ~7.0
2. Aerate to raise pH back up (drives off CO2)
3. Repeat until TA reaches target

## Calcium Hardness Dosing

### Raising Calcium

```python
from pypoolchem import calculate_calcium_dose, ChemicalType

result = calculate_calcium_dose(
    current_ch=200,
    target_ch=350,
    pool_gallons=15000,
    chemical_type=ChemicalType.CALCIUM_CHLORIDE_DIHYDRATE,
)

print(f"Add {result.amount:.1f} {result.unit}")
# Add 441.3 oz
```

### Available Calcium Products

| ChemicalType | Name | Notes |
|--------------|------|-------|
| `CALCIUM_CHLORIDE_ANHYDROUS` | Calcium Chloride 94-97% | More concentrated |
| `CALCIUM_CHLORIDE_DIHYDRATE` | Calcium Chloride 77-80% | Common "flake" form |

### Lowering Calcium

Calcium can only be lowered by water replacement:

```python
from pypoolchem.dosing.calculator import calculate_water_replacement

replacement_pct = calculate_water_replacement(
    current_value=500,  # Current CH
    target_value=350,   # Target CH
    fill_water_value=100,  # CH in your fill water
)

print(f"Replace {replacement_pct:.1f}% of pool water")
# Replace 37.5% of pool water
```

## Cyanuric Acid (Stabilizer) Dosing

### Raising CYA

```python
from pypoolchem import calculate_cya_dose

result = calculate_cya_dose(
    current_cya=30,
    target_cya=50,
    pool_gallons=15000,
)

print(f"Add {result.amount:.1f} {result.unit}")
# Add 40.1 oz
```

### Available CYA Products

| ChemicalType | Name | Notes |
|--------------|------|-------|
| `CYA_GRANULAR` | Cyanuric Acid Granular | Dissolve in sock/bucket |
| `CYA_LIQUID` | Cyanuric Acid Liquid | Easier to dose |

### Lowering CYA

CYA can only be lowered by water replacement:

```python
replacement_pct = calculate_water_replacement(
    current_value=80,
    target_value=50,
)

print(f"Replace {replacement_pct:.1f}% of pool water")
# Replace 37.5% of pool water
```

## Salt Dosing

For salt water generator (SWG) pools.

```python
from pypoolchem import calculate_salt_dose

result = calculate_salt_dose(
    current_salt=2800,
    target_salt=3200,
    pool_gallons=15000,
)

print(f"Add {result.amount:.1f} {result.unit}")
# Add 50.2 lbs
```

**Note:** Salt dose is returned in pounds (lbs), not ounces.

## Borate Dosing

Borates improve water feel and help stabilize pH.

```python
from pypoolchem import calculate_borate_dose, ChemicalType

result = calculate_borate_dose(
    current_borates=0,
    target_borates=30,
    pool_gallons=15000,
    chemical_type=ChemicalType.BORAX_BORATE,
)

print(f"Add {result.amount:.1f} {result.unit}")
# Add 529.9 oz
print(result.notes)
# Requires 252.5 fl oz muriatic acid (31.45%) to neutralize
```

### Available Borate Products

| ChemicalType | Name | Notes |
|--------------|------|-------|
| `BORAX_BORATE` | 20 Mule Team Borax | Raises pH; requires acid to neutralize |
| `BORIC_ACID` | Boric Acid | Barely changes pH; no acid needed |
| `SODIUM_TETRABORATE_PENTAHYDRATE` | ProTeam Supreme Plus | Raises pH; requires acid to neutralize |

When using borax or sodium tetraborate, the result includes a note about required acid. Boric acid
needs none:

```python
result = calculate_borate_dose(0, 30, 15000, ChemicalType.BORIC_ACID)
print(result.notes)
# None
```

## DosingResult Object

All dosing functions return a `DosingResult` with consistent properties:

```python
result = calculate_chlorine_dose(2.0, 5.0, 15000, ChemicalType.CAL_HYPO_73)

result.chemical        # Chemical object with full details
result.chemical.name   # "Cal-Hypo 73%"
result.amount          # 8.3 (primary amount)
result.unit            # "oz"
result.amount_volume   # 0.97 (volume equivalent, or None)
result.volume_unit     # "cups"
result.notes           # Additional information (if any)
```

## Water Replacement Calculator

For parameters that can only be lowered by dilution:

```python
from pypoolchem.dosing.calculator import calculate_water_replacement

# CYA from 80 to 50 (no CYA in fill water)
pct = calculate_water_replacement(80, 50, fill_water_value=0)
# 37.5%

# CH from 500 to 350 (fill water has 100 ppm CH)
pct = calculate_water_replacement(500, 350, fill_water_value=100)
# 37.5%
```

## Best Practices

1. **Add chemicals gradually** - Don't add more than the recommended amount at once
2. **Wait between additions** - Allow 30 minutes to 1 hour for circulation
3. **Test after adding** - Verify levels before adding more
4. **Consider secondary effects** - Trichlor adds CYA, Cal-Hypo adds calcium
5. **Pre-dissolve when needed** - CYA and calcium chloride should be pre-dissolved
6. **Add acid slowly** - Add in front of a return jet with pump running
