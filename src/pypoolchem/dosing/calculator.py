"""Dosing calculation functions for pool chemicals.

All formulas are derived from the TroubleFreePool PoolMath calculator.

Base formula for most chemicals:
    dose_oz = (target - current) * pool_gallons / multiplier

pH adjustment is more complex and depends on the pH itself, TA, and borates.
"""

import math

from pydantic import BaseModel, Field

from pypoolchem.chemistry.constants import FL_OZ_PER_CUP
from pypoolchem.chemistry.factors import calculate_ph_buffer_factor
from pypoolchem.dosing.chemicals import (
    ACID_TYPES,
    BORATE_ACID_FACTORS,
    Chemical,
    ChemicalType,
    get_chemical,
)
from pypoolchem.exceptions import CalculationError, ValidationError

# Below this TA the pH dose formula tends to overshoot (lowest TA minimum in the target ranges)
_LOW_TA = 50


class DosingResult(BaseModel, frozen=True):
    """Result of a dosing calculation.

    Attributes:
        chemical: The chemical to add.
        amount: Amount to add.
        unit: Unit of measurement.
        amount_volume: Amount in volume units (if different from weight).
        volume_unit: Volume unit (if applicable).
        notes: Additional notes or warnings.
    """

    chemical: Chemical
    amount: float = Field(description="Amount to add (weight)")
    unit: str = Field(description="Unit of measurement")
    amount_volume: float | None = Field(
        default=None,
        description="Amount in volume units",
    )
    volume_unit: str | None = Field(default=None, description="Volume unit")
    notes: str | None = Field(default=None, description="Additional notes")


def _validate_inputs(pool_gallons: float, **values: float) -> None:
    """Reject readings that can't be real, so they never turn into a dose.

    Args:
        pool_gallons: Pool volume in US gallons. Must be above 0.
        **values: Readings and targets by name. Must be finite and not negative.

    Raises:
        ValidationError: If a value is out of range.
    """
    if not math.isfinite(pool_gallons) or pool_gallons <= 0:
        raise ValidationError(f"pool_gallons must be greater than 0, got {pool_gallons}")
    for name, value in values.items():
        if not math.isfinite(value) or value < 0:
            raise ValidationError(f"{name} must be 0 or greater, got {value}")


def _volume_in_cups(chemical: Chemical, amount: float) -> tuple[float | None, str | None]:
    """Convert a weight in ounces to US cups for chemicals measured by volume.

    Args:
        chemical: The chemical being dosed.
        amount: Weight in ounces.

    Returns:
        Tuple of (cups, "cups"), or (None, None) if there is no volume equivalent.
    """
    if not chemical.volume_factor:
        return None, None
    return round(amount * chemical.volume_factor / FL_OZ_PER_CUP, 2), "cups"


def calculate_chlorine_dose(
    current_fc: float,
    target_fc: float,
    pool_gallons: float,
    chemical_type: ChemicalType = ChemicalType.BLEACH_12_5,
) -> DosingResult:
    """Calculate chlorine dose to reach target FC.

    Args:
        current_fc: Current free chlorine in ppm.
        target_fc: Target free chlorine in ppm.
        pool_gallons: Pool volume in US gallons.
        chemical_type: Type of chlorine to use.

    Returns:
        DosingResult with amount to add.

    Raises:
        ValidationError: If a reading, target or the volume is not a usable number.

    Example:
        >>> result = calculate_chlorine_dose(2.0, 5.0, 15000)
        >>> print(f"Add {result.amount:.1f} {result.unit}")
    """
    chemical = get_chemical(chemical_type)
    _validate_inputs(pool_gallons, current_fc=current_fc, target_fc=target_fc)
    fc_change = target_fc - current_fc

    if fc_change <= 0:
        return DosingResult(
            chemical=chemical,
            amount=0,
            unit=chemical.unit,
            notes="FC is already at or above target",
        )

    amount = (fc_change * pool_gallons) / chemical.multiplier

    amount_volume, volume_unit = _volume_in_cups(chemical, amount)

    return DosingResult(
        chemical=chemical,
        amount=round(amount, 2),
        unit=chemical.unit,
        amount_volume=amount_volume,
        volume_unit=volume_unit,
    )


def calculate_ph_dose(
    current_ph: float,
    target_ph: float,
    pool_gallons: float,
    total_alkalinity: float,
    temperature_f: float = 80,  # noqa: ARG001 - Kept for compatibility
    borates: float = 0,
    *,
    raise_ph: bool | None = None,
    chemical_type: ChemicalType | None = None,
) -> DosingResult:
    """Calculate pH adjustment dose.

    pH adjustment is complex because the dose depends on the pH range, TA, and borates.
    The function automatically determines whether to raise or lower pH. If the chosen
    chemical would move pH away from the target, the amount is 0 and the notes say why.

    Args:
        current_ph: Current pH level.
        target_ph: Target pH level.
        pool_gallons: Pool volume in US gallons.
        total_alkalinity: Total alkalinity in ppm.
        temperature_f: Not used. The dose does not depend on temperature; the parameter
            is kept so existing callers keep working.
        borates: Borate level in ppm (affects pH buffering).
        raise_ph: Pick the default chemical for raising (True) or lowering (False) pH.
        chemical_type: Specific chemical to use (auto-selected if None).

    Returns:
        DosingResult with amount to add.

    Raises:
        CalculationError: If chemical_type is not a pH adjustment chemical.
        ValidationError: If a reading, target or the volume is not a usable number.

    Example:
        >>> result = calculate_ph_dose(7.8, 7.5, 15000, 80)
        >>> print(f"Add {result.amount:.1f} {result.unit} of {result.chemical.name}")
    """
    _validate_inputs(
        pool_gallons,
        current_ph=current_ph,
        target_ph=target_ph,
        total_alkalinity=total_alkalinity,
        borates=borates,
    )
    ph_change = target_ph - current_ph

    # Determine direction
    if raise_ph is None:
        raise_ph = ph_change > 0

    # Select default chemical if not specified
    if chemical_type is None:
        chemical_type = ChemicalType.SODA_ASH if raise_ph else ChemicalType.MURIATIC_ACID_31_45

    chemical = get_chemical(chemical_type)
    if chemical.affects != "ph":
        raise CalculationError(f"{chemical.name} is not a pH adjustment chemical")

    if abs(ph_change) < 0.01:
        return DosingResult(
            chemical=chemical,
            amount=0,
            unit=chemical.unit,
            notes="pH is already at target",
        )

    # Never return a dose that would move pH away from the target
    is_acid = chemical_type in ACID_TYPES
    if is_acid and ph_change > 0:
        return DosingResult(
            chemical=chemical,
            amount=0,
            unit=chemical.unit,
            notes="pH is below target. Acid would lower it further; raise pH with aeration, "
            "soda ash, or borax.",
        )
    if not is_acid and ph_change < 0:
        return DosingResult(
            chemical=chemical,
            amount=0,
            unit=chemical.unit,
            notes=f"pH is above target. {chemical.name} would raise it further; "
            "lower pH with acid.",
        )

    buffer_factor = calculate_ph_buffer_factor(
        (current_ph + target_ph) / 2, total_alkalinity, borates
    )
    amount = abs(ph_change) * buffer_factor * pool_gallons / chemical.multiplier

    amount_volume, volume_unit = _volume_in_cups(chemical, amount)

    notes = None
    if is_acid and total_alkalinity < _LOW_TA:
        notes = (
            f"TA is below {_LOW_TA} ppm, so acid can lower pH more than expected. "
            "Raise TA first, or add the acid in small steps and retest."
        )

    return DosingResult(
        chemical=chemical,
        amount=round(amount, 2),
        unit=chemical.unit,
        amount_volume=amount_volume,
        volume_unit=volume_unit,
        notes=notes,
    )


def calculate_alkalinity_dose(
    current_ta: float,
    target_ta: float,
    pool_gallons: float,
    chemical_type: ChemicalType = ChemicalType.BAKING_SODA,
) -> DosingResult:
    """Calculate alkalinity adjustment dose.

    Args:
        current_ta: Current total alkalinity in ppm.
        target_ta: Target total alkalinity in ppm.
        pool_gallons: Pool volume in US gallons.
        chemical_type: Chemical to use (default: baking soda).

    Returns:
        DosingResult with amount to add.

    Raises:
        ValidationError: If a reading, target or the volume is not a usable number.

    Example:
        >>> result = calculate_alkalinity_dose(60, 80, 15000)
        >>> print(f"Add {result.amount:.1f} {result.unit}")
    """
    chemical = get_chemical(chemical_type)
    _validate_inputs(pool_gallons, current_ta=current_ta, target_ta=target_ta)
    ta_change = target_ta - current_ta

    if ta_change <= 0:
        return DosingResult(
            chemical=chemical,
            amount=0,
            unit=chemical.unit,
            notes="TA is already at or above target. Lower TA with acid + aeration.",
        )

    amount = (ta_change * pool_gallons) / chemical.multiplier

    amount_volume, volume_unit = _volume_in_cups(chemical, amount)

    return DosingResult(
        chemical=chemical,
        amount=round(amount, 2),
        unit=chemical.unit,
        amount_volume=amount_volume,
        volume_unit=volume_unit,
    )


def calculate_calcium_dose(
    current_ch: float,
    target_ch: float,
    pool_gallons: float,
    chemical_type: ChemicalType = ChemicalType.CALCIUM_CHLORIDE_DIHYDRATE,
) -> DosingResult:
    """Calculate calcium hardness adjustment dose.

    Args:
        current_ch: Current calcium hardness in ppm.
        target_ch: Target calcium hardness in ppm.
        pool_gallons: Pool volume in US gallons.
        chemical_type: Chemical to use (default: calcium chloride dihydrate/flake).

    Returns:
        DosingResult with amount to add.

    Raises:
        ValidationError: If a reading, target or the volume is not a usable number.

    Example:
        >>> result = calculate_calcium_dose(200, 300, 15000)
        >>> print(f"Add {result.amount:.1f} {result.unit}")
    """
    chemical = get_chemical(chemical_type)
    _validate_inputs(pool_gallons, current_ch=current_ch, target_ch=target_ch)
    ch_change = target_ch - current_ch

    if ch_change <= 0:
        return DosingResult(
            chemical=chemical,
            amount=0,
            unit=chemical.unit,
            notes="CH is already at or above target. Lower CH with water replacement.",
        )

    amount = (ch_change * pool_gallons) / chemical.multiplier

    amount_volume, volume_unit = _volume_in_cups(chemical, amount)

    return DosingResult(
        chemical=chemical,
        amount=round(amount, 2),
        unit=chemical.unit,
        amount_volume=amount_volume,
        volume_unit=volume_unit,
    )


def calculate_cya_dose(
    current_cya: float,
    target_cya: float,
    pool_gallons: float,
    chemical_type: ChemicalType = ChemicalType.CYA_GRANULAR,
) -> DosingResult:
    """Calculate cyanuric acid (stabilizer) dose.

    Args:
        current_cya: Current CYA level in ppm.
        target_cya: Target CYA level in ppm.
        pool_gallons: Pool volume in US gallons.
        chemical_type: Chemical to use (default: granular CYA).

    Returns:
        DosingResult with amount to add.

    Raises:
        ValidationError: If a reading, target or the volume is not a usable number.

    Example:
        >>> result = calculate_cya_dose(30, 50, 15000)
        >>> print(f"Add {result.amount:.1f} {result.unit}")
    """
    chemical = get_chemical(chemical_type)
    _validate_inputs(pool_gallons, current_cya=current_cya, target_cya=target_cya)
    cya_change = target_cya - current_cya

    if cya_change <= 0:
        return DosingResult(
            chemical=chemical,
            amount=0,
            unit=chemical.unit,
            notes="CYA is already at or above target. Lower CYA with water replacement.",
        )

    amount = (cya_change * pool_gallons) / chemical.multiplier

    amount_volume, volume_unit = _volume_in_cups(chemical, amount)

    return DosingResult(
        chemical=chemical,
        amount=round(amount, 2),
        unit=chemical.unit,
        amount_volume=amount_volume,
        volume_unit=volume_unit,
    )


def calculate_salt_dose(
    current_salt: float,
    target_salt: float,
    pool_gallons: float,
) -> DosingResult:
    """Calculate salt dose for SWG pools.

    Args:
        current_salt: Current salt level in ppm.
        target_salt: Target salt level in ppm.
        pool_gallons: Pool volume in US gallons.

    Returns:
        DosingResult with amount to add in lbs.

    Raises:
        ValidationError: If a reading, target or the volume is not a usable number.

    Example:
        >>> result = calculate_salt_dose(2800, 3200, 15000)
        >>> print(f"Add {result.amount:.1f} {result.unit}")
    """
    chemical = get_chemical(ChemicalType.POOL_SALT)
    _validate_inputs(pool_gallons, current_salt=current_salt, target_salt=target_salt)
    salt_change = target_salt - current_salt

    if salt_change <= 0:
        return DosingResult(
            chemical=chemical,
            amount=0,
            unit="lbs",
            notes="Salt is already at or above target. Lower salt with water replacement.",
        )

    amount_oz = (salt_change * pool_gallons) / chemical.multiplier
    amount_lbs = amount_oz / 16  # Convert oz to lbs

    return DosingResult(
        chemical=chemical,
        amount=round(amount_lbs, 1),
        unit="lbs",
        notes=f"Approximately {round(amount_oz, 1)} oz",
    )


def calculate_borate_dose(
    current_borates: float,
    target_borates: float,
    pool_gallons: float,
    chemical_type: ChemicalType = ChemicalType.BORAX_BORATE,
) -> DosingResult:
    """Calculate borate dose.

    Note: Borax and sodium tetraborate pentahydrate raise pH, so they require
    muriatic acid to neutralize the pH effect. Boric acid does not.

    Args:
        current_borates: Current borate level in ppm.
        target_borates: Target borate level in ppm.
        pool_gallons: Pool volume in US gallons.
        chemical_type: Chemical to use (default: borax).

    Returns:
        DosingResult with amount to add.

    Raises:
        ValidationError: If a reading, target or the volume is not a usable number.

    Example:
        >>> result = calculate_borate_dose(0, 30, 15000)
        >>> print(f"Add {result.amount:.1f} {result.unit}")
    """
    chemical = get_chemical(chemical_type)
    _validate_inputs(pool_gallons, current_borates=current_borates, target_borates=target_borates)
    borate_change = target_borates - current_borates

    if borate_change <= 0:
        return DosingResult(
            chemical=chemical,
            amount=0,
            unit=chemical.unit,
            notes="Borates already at or above target.",
        )

    amount = (borate_change * pool_gallons) / chemical.multiplier

    # Borax and tetraborate are alkaline; boric acid needs no muriatic acid
    notes = None
    if chemical_type in BORATE_ACID_FACTORS:
        acid_fl_oz = amount * BORATE_ACID_FACTORS[chemical_type]
        notes = f"Requires {acid_fl_oz:.1f} fl oz muriatic acid (31.45%) to neutralize"

    amount_volume, volume_unit = _volume_in_cups(chemical, amount)

    return DosingResult(
        chemical=chemical,
        amount=round(amount, 2),
        unit=chemical.unit,
        amount_volume=amount_volume,
        volume_unit=volume_unit,
        notes=notes,
    )


def calculate_water_replacement(
    current_value: float,
    target_value: float,
    fill_water_value: float = 0,
) -> float:
    """Calculate percentage of water to replace to reach target.

    Used for lowering CYA, CH, or Salt which can only be reduced by dilution.

    Formula:
        For CYA/Salt (fill water assumed 0):
            replacement_% = 100 - (target / current) * 100

        For CH (fill water has some CH):
            replacement_% = 100 - ((target - fill) / (current - fill)) * 100

    Args:
        current_value: Current level in ppm.
        target_value: Target level in ppm.
        fill_water_value: Level in fill water (default 0).

    Returns:
        Percentage of water to replace.

    Raises:
        CalculationError: If the fill water is above the target, so replacing water
            can't reach it.

    Example:
        >>> calculate_water_replacement(80, 50)  # CYA from 80 to 50
        37.5
    """
    if current_value <= target_value:
        return 0.0

    if fill_water_value > target_value:
        raise CalculationError("Fill water is above the target, so replacing water can't reach it")

    if fill_water_value == 0:
        # Simple formula for CYA/Salt
        return 100 - (target_value / current_value) * 100
    # Formula for CH with fill water
    return 100 - ((target_value - fill_water_value) / (current_value - fill_water_value)) * 100
