"""Predict chemistry effects of adding chemicals to pool water.

Given a chemical addition, calculate the expected change in water chemistry.
This allows users to see what will happen before actually adding chemicals.
"""

from collections import defaultdict

from pypoolchem.chemistry.equilibrium import predict_equilibrium_ph
from pypoolchem.dosing.chemicals import ChemicalType, get_chemical
from pypoolchem.models.water import WaterChemistry
from pypoolchem.utils.validators import validate_inputs, validate_non_negative, validate_ph

# Carbonate added per unit of alkalinity (Na2CO3 has one carbonate per two charges)
_CARBONATE_PER_ALKALINITY: dict[ChemicalType, float] = {
    ChemicalType.SODA_ASH: 0.5,
    ChemicalType.BAKING_SODA: 1.0,
}


def predict_effect(
    water: WaterChemistry,
    chemical_type: ChemicalType,
    amount_oz: float,
    pool_gallons: float,
) -> WaterChemistry:
    """Predict water chemistry after adding a chemical.

    Uses the chemical's effect multipliers to calculate the expected
    changes to each water parameter.

    Formula for each effect except pH:
        new_value = current_value + (amount_oz / pool_gallons) * multiplier

    pH depends on how strongly the water is buffered, so it is predicted from the
    carbonate, CYA and borate equilibrium instead. It describes the water right after
    mixing; afterwards pH usually drifts up as CO2 escapes. For trichlor, dichlor and
    chlorine gas, pH and TA include the acid formed as the chlorine is used up.

    TDS rises by the salt added, including salt from chlorine products. Other dissolved
    chemicals are not counted.

    To predict several additions, use predict_multiple_effects instead of calling this
    repeatedly. Results are rounded and TA can't go below 0, so a chain of calls loses
    information.

    Args:
        water: Current water chemistry.
        chemical_type: Type of chemical to add.
        amount_oz: Amount of chemical in ounces (fluid ounces for liquids).
        pool_gallons: Pool volume in US gallons.

    Returns:
        New WaterChemistry with predicted values.

    Raises:
        ValidationError: If the amount or the volume is not a usable number, the
            current pH is outside 6-9, or another reading is infinite.

    Example:
        >>> water = WaterChemistry(
        ...     ph=7.5, temperature_f=84, free_chlorine=2.0,
        ...     calcium_hardness=300, total_alkalinity=80, cyanuric_acid=50
        ... )
        >>> new_water = predict_effect(water, ChemicalType.TRICHLOR, 8, 15000)
        >>> print(f"New FC: {new_water.free_chlorine:.1f}")
        >>> print(f"New CYA: {new_water.cyanuric_acid:.1f}")
    """
    return predict_multiple_effects(water, [(chemical_type, amount_oz)], pool_gallons)


def predict_multiple_effects(
    water: WaterChemistry,
    additions: list[tuple[ChemicalType, float]],
    pool_gallons: float,
) -> WaterChemistry:
    """Predict water chemistry after adding multiple chemicals.

    Adds up all the additions, then calculates the result once. The order doesn't matter.

    Args:
        water: Current water chemistry.
        additions: List of (chemical_type, amount_oz) tuples.
        pool_gallons: Pool volume in US gallons.

    Returns:
        New WaterChemistry with predicted values after all additions.

    Raises:
        ValidationError: If an amount or the volume is not a usable number, the
            current pH is outside 6-9, or another reading is infinite.

    Example:
        >>> water = WaterChemistry(
        ...     ph=7.8, temperature_f=84, free_chlorine=2.0,
        ...     calcium_hardness=300, total_alkalinity=80, cyanuric_acid=50
        ... )
        >>> additions = [
        ...     (ChemicalType.MURIATIC_ACID_31_45, 16),
        ...     (ChemicalType.BLEACH_12_5, 64),
        ... ]
        >>> new_water = predict_multiple_effects(water, additions, 15000)
    """
    validate_ph(ph=water.ph)
    validate_non_negative(
        free_chlorine=water.free_chlorine,
        combined_chlorine=water.combined_chlorine,
        total_alkalinity=water.total_alkalinity,
        calcium_hardness=water.calcium_hardness,
        cyanuric_acid=water.cyanuric_acid,
        salt=water.salt,
        borates=water.borates,
        tds=water.tds,
    )
    added: defaultdict[str, float] = defaultdict(float)
    carbonate_added = 0.0

    for chemical_type, amount_oz in additions:
        validate_inputs(pool_gallons, amount_oz=amount_oz)
        chemical = get_chemical(chemical_type)
        # pH multipliers are not used here, because pH is calculated below
        effects = {chemical.affects: chemical.multiplier} | chemical.secondary_effects
        for parameter, multiplier in effects.items():
            added[parameter] += amount_oz / pool_gallons * multiplier
        carbonate_added += (
            amount_oz
            / pool_gallons
            * effects.get("total_alkalinity", 0)
            * _CARBONATE_PER_ALKALINITY.get(chemical_type, 0)
        )

    new_ph = predict_equilibrium_ph(
        water.ph,
        water.total_alkalinity,
        water.cyanuric_acid,
        water.borates,
        alkalinity_added=added["total_alkalinity"],
        carbonate_added=carbonate_added,
        cyanuric_acid_added=added["cyanuric_acid"],
        borates_added=added["borates"],
    )

    return WaterChemistry(
        ph=round(new_ph, 2),
        temperature_f=water.temperature_f,
        free_chlorine=round(water.free_chlorine + added["free_chlorine"], 1),
        combined_chlorine=round(water.combined_chlorine, 1),
        total_alkalinity=round(max(0, water.total_alkalinity + added["total_alkalinity"]), 0),
        calcium_hardness=round(water.calcium_hardness + added["calcium_hardness"], 0),
        cyanuric_acid=round(water.cyanuric_acid + added["cyanuric_acid"], 0),
        salt=round(water.salt + added["salt"], 0),
        borates=round(water.borates + added["borates"], 0),
        tds=water.tds + round(added["salt"], 0),
    )
