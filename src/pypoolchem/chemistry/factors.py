"""Factor calculations for water balance indices.

These functions calculate the intermediate factors used in LSI and CSI calculations.
"""

import math

from pypoolchem.chemistry.constants import (
    LSI_CALCIUM_OFFSET,
    LSI_TDS_COEFFICIENT,
    LSI_TDS_REFERENCE,
    interpolate_temperature_factor,
)
from pypoolchem.config import active_config


def calculate_carbonate_alkalinity(
    total_alkalinity: float,
    cyanuric_acid: float,
    ph: float,
    borates: float = 0,
) -> float:
    """Calculate carbonate alkalinity corrected for CYA and borates.

    Cyanuric acid and borates contribute to total alkalinity but not to
    the carbonate alkalinity that affects water balance.

    Formula:
        CarbAlk = TA - (0.38772 * CYA) / (1 + 10^(6.83 - pH))
                     - (4.63 * Borate) / (1 + 10^(9.11 - pH))

    Args:
        total_alkalinity: Total alkalinity in ppm as CaCO3.
        cyanuric_acid: Cyanuric acid in ppm.
        ph: Water pH level.
        borates: Borate level in ppm (default 0).

    Returns:
        Carbonate alkalinity in ppm as CaCO3.

    Example:
        >>> calculate_carbonate_alkalinity(80, 50, 7.5)
        73.77...
    """
    config = active_config()

    # CYA correction
    cya_correction = (config.cya_coefficient * cyanuric_acid) / (
        1 + 10 ** (config.cya_ph_constant - ph)
    )

    # Borate correction
    borate_correction = 0.0
    if borates > 0:
        borate_correction = (config.borate_coefficient * borates) / (
            1 + 10 ** (config.borate_ph_constant - ph)
        )

    carbonate_alk = total_alkalinity - cya_correction - borate_correction

    # Carbonate alkalinity cannot be negative
    return max(0.0, carbonate_alk)


def calculate_ionic_strength(
    calcium_hardness: float,
    total_alkalinity: float,
    salt: float = 0,
) -> float:
    """Calculate ionic strength for CSI calculation.

    Formula:
        extra_NaCl = max(0, Salt - 1.1678 * CH)
        Ionic = (1.5 * CH + TA) / 50045 + extra_NaCl / 58440

    Args:
        calcium_hardness: Calcium hardness in ppm as CaCO3.
        total_alkalinity: Total alkalinity in ppm as CaCO3.
        salt: Salt level in ppm (default 0).

    Returns:
        Ionic strength value (dimensionless).

    Example:
        >>> calculate_ionic_strength(300, 80, 3200)
        0.0545...
    """
    config = active_config()

    # Calculate excess NaCl (salt not bound to calcium)
    extra_nacl = max(0.0, salt - config.ch_to_nacl_ratio * calcium_hardness)

    # Calculate ionic strength
    return (
        config.ionic_ch_coefficient * calcium_hardness
        + config.ionic_ta_coefficient * total_alkalinity
    ) / config.ionic_divisor + extra_nacl / config.ionic_nacl_divisor


def calculate_temperature_factor(temperature_f: float) -> float:
    """Calculate temperature factor for LSI calculation.

    Uses a lookup table with linear interpolation between values.

    Args:
        temperature_f: Water temperature in Fahrenheit.

    Returns:
        Temperature factor (TF) for LSI calculation.

    Example:
        >>> calculate_temperature_factor(84)
        0.7
    """
    return interpolate_temperature_factor(temperature_f, active_config().temperature_factors)


def calculate_calcium_factor(calcium_hardness: float) -> float:
    """Calculate calcium hardness factor for LSI calculation.

    Formula: CF = log10(CH as CaCO3) - 0.4

    The 0.4 converts hardness as CaCO3 to calcium: log10(40.08 / 100.09) = -0.397.

    Args:
        calcium_hardness: Calcium hardness in ppm as CaCO3.

    Returns:
        Calcium factor (CF) for LSI calculation.

    Raises:
        ValueError: If calcium_hardness is <= 0.

    Example:
        >>> calculate_calcium_factor(300)
        2.077...
    """
    if calcium_hardness <= 0:
        raise ValueError("Calcium hardness must be greater than 0")
    return math.log10(calcium_hardness) - LSI_CALCIUM_OFFSET


def calculate_tds_factor(tds: float) -> float:
    """Calculate the total dissolved solids factor, which LSI subtracts.

    Dissolved solids, mostly salt, make calcium carbonate more soluble. The same water is
    more corrosive when it is salty.

    Formula: TDSF = 12.1 + 0.333 * log10(TDS / 500), and 12.1 below 500 ppm

    At 1000-4000 ppm this is within 0.02 of the table Orenda publishes (12.19 at 1000 ppm,
    12.35 at 3000 ppm). Below 1000 ppm Orenda uses a flat 12.1.
    Wojtowicz fitted the slope for 500-5000 ppm; higher values are extrapolated.

    Args:
        tds: Total dissolved solids in ppm, including salt.

    Returns:
        TDS factor for LSI calculation.

    Example:
        >>> round(calculate_tds_factor(3000), 2)
        12.36

    References:
        - Wojtowicz, J.A. (1998). "A Revised and Updated Saturation Index Equation".
          Journal of the Swimming Pool and Spa Industry 3(1), 28-34.
        - APSP Fact Sheet "Water Balance Indexes" (2017): 12.1 is for about 500 ppm.
    """
    return active_config().lsi_constant + LSI_TDS_COEFFICIENT * math.log10(
        max(tds, LSI_TDS_REFERENCE) / LSI_TDS_REFERENCE
    )


def calculate_ph_buffer_factor(
    ph: float,
    total_alkalinity: float,
    borates: float = 0,
) -> float:
    """Calculate how strongly the water resists a pH change.

    This is the pH-dependent part of the PoolMath acid/base dosing formula. The dose
    needed for a pH change is proportional to it.

    Formula:
        carbonate = (192.1626 - 60.1221*pH + 6.0752*pH^2 - 0.1943*pH^3) * (TA + 13.91) / 114.6
        borate = (-5.476259 + 2.414292*pH - 0.355882*pH^2 + 0.01755*pH^3) * Borates

    The polynomials are only meaningful for pool water, so pH is limited to 6-9 here.
    Borates don't buffer at low pH, where their polynomial would go below zero.

    Args:
        ph: Water pH. For a dose, use the midpoint of current and target pH.
        total_alkalinity: Total alkalinity in ppm as CaCO3.
        borates: Borate level in ppm (default 0).

    Returns:
        Buffer factor (dimensionless, about 1 at pH 7.5 and TA 100).

    Example:
        >>> round(calculate_ph_buffer_factor(7.65, 80), 3)
        0.637

    References:
        - https://www.troublefreepool.com/calc.html (CalcPH)
    """
    ph = min(max(ph, 6.0), 9.0)
    carbonate = (
        (192.1626 - 60.1221 * ph + 6.0752 * ph**2 - 0.1943 * ph**3)
        * (total_alkalinity + 13.91)
        / 114.6
    )
    borate = (-5.476259 + 2.414292 * ph - 0.355882 * ph**2 + 0.01755 * ph**3) * borates
    return carbonate + max(0.0, borate)


def calculate_alkalinity_factor(alkalinity: float) -> float:
    """Calculate alkalinity factor for LSI calculation.

    Formula: AF = log10(Alkalinity as CaCO3)

    Args:
        alkalinity: Alkalinity in ppm as CaCO3 (should be carbonate alkalinity).

    Returns:
        Alkalinity factor (AF) for LSI calculation.

    Raises:
        ValueError: If alkalinity is <= 0.

    Example:
        >>> calculate_alkalinity_factor(80)
        1.903...
    """
    if alkalinity <= 0:
        raise ValueError("Alkalinity must be greater than 0")
    return math.log10(alkalinity)
