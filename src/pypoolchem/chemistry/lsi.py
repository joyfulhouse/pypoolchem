"""Langelier Saturation Index (LSI) calculation.

LSI is the traditional water balance formula used by Orenda and others.
It uses a simpler approach than CSI but is still widely used.

Formula:
    LSI = pH + TF + CF + AF - TDSF

Where:
    pH = measured pH value
    TF = Temperature Factor (from lookup table)
    CF = Calcium Factor = log10(CH as CaCO3) - 0.4
    AF = Alkalinity Factor = log10(Carbonate Alkalinity)
    TDSF = TDS Factor = 12.1 up to 500 ppm, 12.2 at 1000 ppm, 12.36 at 3000 ppm

LSI Interpretation:
    ≤ -0.31: Aggressive (corrosive water)
    -0.30 to -0.01: Acceptable (close to balanced)
    0.00 to +0.30: Ideal (perfectly balanced)
    ≥ +0.31: Over-saturated (scale-forming)
"""

import math

from pypoolchem.chemistry.constants import (
    get_cya_correction_factor,
)
from pypoolchem.chemistry.factors import (
    calculate_calcium_factor,
    calculate_tds_factor,
    calculate_temperature_factor,
)
from pypoolchem.config import active_config
from pypoolchem.exceptions import CalculationError
from pypoolchem.models.water import WaterChemistry
from pypoolchem.utils.validators import (
    validate_non_negative,
    validate_ph,
    validate_temperature,
)


def calculate_lsi(
    water: WaterChemistry | None = None,
    *,
    ph: float | None = None,
    temperature_f: float | None = None,
    calcium_hardness: float | None = None,
    total_alkalinity: float | None = None,
    cyanuric_acid: float = 0,
    tds: float = 1000,
) -> float:
    """Calculate the Langelier Saturation Index (LSI).

    LSI indicates whether water is corrosive (negative), balanced (zero),
    or scale-forming (positive). This is the traditional formula used by
    Orenda and many pool professionals.

    Can be called with a WaterChemistry object or individual parameters.

    Args:
        water: WaterChemistry object with all parameters.
        ph: Water pH, from 6 to 9 (7.0-8.0 typical for pools).
        temperature_f: Water temperature in Fahrenheit, from 32 to 120.
        calcium_hardness: Calcium hardness in ppm as CaCO3.
        total_alkalinity: Total alkalinity in ppm as CaCO3.
        cyanuric_acid: Cyanuric acid in ppm (default 0, used for alkalinity correction).
        tds: Total dissolved solids in ppm, including salt (default 1000). With a
            WaterChemistry object, its salt level is used if that is higher than its TDS.

    Returns:
        LSI value. Ideal range is -0.3 to +0.3.

    Raises:
        CalculationError: If required parameters are missing, or calcium or carbonate
            alkalinity is zero.
        ValidationError: If a reading is out of range, such as pH 0 from an idle sensor.

    Example:
        >>> water = WaterChemistry(
        ...     ph=7.5, temperature_f=84, calcium_hardness=300,
        ...     total_alkalinity=80, cyanuric_acid=50
        ... )
        >>> lsi = calculate_lsi(water)
        >>> print(f"LSI: {lsi:.2f}")

        >>> # Or with individual parameters:
        >>> lsi = calculate_lsi(
        ...     ph=7.5, temperature_f=84, calcium_hardness=300,
        ...     total_alkalinity=80, cyanuric_acid=50
        ... )
    """
    # Extract values from WaterChemistry or use individual parameters
    if water is not None:
        ph = water.ph
        temperature_f = water.temperature_f
        calcium_hardness = water.calcium_hardness
        total_alkalinity = water.total_alkalinity
        cyanuric_acid = water.cyanuric_acid
        # Salt is part of TDS, so TDS can't be lower. Often only salt is measured.
        tds = max(water.tds, water.salt)

    # Validate required parameters
    if ph is None:
        raise CalculationError("pH is required for LSI calculation")
    if temperature_f is None:
        raise CalculationError("Temperature is required for LSI calculation")
    if calcium_hardness is None:
        raise CalculationError("Calcium hardness is required for LSI calculation")
    if total_alkalinity is None:
        raise CalculationError("Total alkalinity is required for LSI calculation")

    # Validate ranges
    validate_ph(ph=ph)
    validate_temperature(temperature_f)
    validate_non_negative(
        calcium_hardness=calcium_hardness,
        total_alkalinity=total_alkalinity,
        cyanuric_acid=cyanuric_acid,
        tds=tds,
    )
    if calcium_hardness <= 0:
        raise CalculationError("Calcium hardness must be greater than 0")

    # Calculate carbonate alkalinity using CYA correction
    # Orenda uses a simpler correction: TA - (CYA * correction_factor)
    cya_correction_factor = get_cya_correction_factor(ph, active_config().cya_correction_factors)
    carbonate_alk = total_alkalinity - (cyanuric_acid * cya_correction_factor)

    if carbonate_alk <= 0:
        raise CalculationError("Carbonate alkalinity is too low (CYA correction exceeds TA)")

    # Calculate factors
    tf = calculate_temperature_factor(temperature_f)  # Temperature factor
    cf = calculate_calcium_factor(calcium_hardness)  # Calcium factor
    af = math.log10(carbonate_alk)  # Alkalinity factor

    # Calculate LSI
    return ph + tf + cf + af - calculate_tds_factor(tds)


def interpret_lsi(lsi: float) -> str:
    """Interpret an LSI value using Orenda-style color coding.

    Args:
        lsi: The LSI value to interpret.

    Returns:
        Human-readable interpretation of the LSI value with color indicator.

    Example:
        >>> interpret_lsi(0.15)
        'Green - Ideal (perfectly balanced)'
    """
    if lsi <= -0.31:
        return "Red - Aggressive (corrosive, will etch surfaces)"
    if lsi < 0:
        return "Yellow - Acceptable (close to balanced)"
    if lsi <= 0.30:
        return "Green - Ideal (perfectly balanced)"
    return "Purple - Over-saturated (scale-forming)"
