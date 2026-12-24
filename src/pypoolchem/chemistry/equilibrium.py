"""Closed-system acid/base equilibrium for predicting pH.

Pool water is buffered by carbonate, cyanuric acid and borates. Given pH, total alkalinity,
CYA and borates, the amount of dissolved carbonate follows. After a chemical addition, the new
pH is the one at which the charges balance again.

This assumes no CO2 enters or leaves the water, so it describes the water right after mixing.
It is unreliable for water that starts below pH 4.5, where the carbonate level is unknown.

References:
    - Plummer, L.N. and Busenberg, E. (1982). Geochimica et Cosmochimica Acta 46, 1011-1040.
      Carbonic acid pK1 = 6.35 and pK2 = 10.33 at 25 C.
    - Stumm, W. and Morgan, J.J. (1996). "Aquatic Chemistry". Alkalinity and the Davies equation.
"""

from pypoolchem.chemistry.constants import (
    BORATE_COEFFICIENT,
    BORATE_PH_CONSTANT,
    CYA_COEFFICIENT,
    CYA_PH_CONSTANT,
)

# pK1 and pK2 adjusted with the Davies equation to ionic strength 0.01 (typical pool water)
_PK1 = 6.31
_PK2 = 10.20
_PKW = 13.95

# ppm as CaCO3 per eq/L
_CACO3_PPM_PER_EQUIVALENT = 50045

# TA is measured by adding acid until about this pH, so below it TA says nothing
_TA_ENDPOINT_PH = 4.5

_MIN_PH = 0.0
_MAX_PH = 14.0


def _non_carbonate_alkalinity(ph: float, cyanuric_acid: float, borates: float) -> float:
    """Calculate alkalinity from CYA, borates and water itself, in ppm as CaCO3."""
    return (
        CYA_COEFFICIENT * cyanuric_acid / (1 + 10 ** (CYA_PH_CONSTANT - ph))
        + BORATE_COEFFICIENT * borates / (1 + 10 ** (BORATE_PH_CONSTANT - ph))
        + _CACO3_PPM_PER_EQUIVALENT * (10 ** (ph - _PKW) - 10**-ph)
    )


def _carbonate_charge(ph: float) -> float:
    """Calculate alkalinity per unit of total dissolved carbonate (0 to 2)."""
    h = 10**-ph
    k1 = 10**-_PK1
    k2 = 10**-_PK2
    return (k1 * h + 2 * k1 * k2) / (h * h + k1 * h + k1 * k2)


def predict_equilibrium_ph(
    ph: float,
    total_alkalinity: float,
    cyanuric_acid: float = 0,
    borates: float = 0,
    *,
    alkalinity_added: float = 0,
    carbonate_added: float = 0,
    cyanuric_acid_added: float = 0,
    borates_added: float = 0,
) -> float:
    """Predict pH after adding chemicals to the water.

    Args:
        ph: Current pH.
        total_alkalinity: Current total alkalinity in ppm as CaCO3.
        cyanuric_acid: Current CYA in ppm.
        borates: Current borate level in ppm.
        alkalinity_added: Alkalinity added in ppm as CaCO3. Negative for acids.
        carbonate_added: Carbonate added, in the same units as alkalinity (one unit of
            carbonate per unit of alkalinity for baking soda, half a unit for soda ash).
        cyanuric_acid_added: CYA added in ppm.
        borates_added: Borates added in ppm.

    Returns:
        Predicted pH.

    Example:
        >>> round(predict_equilibrium_ph(7.8, 100, alkalinity_added=-5), 2)
        7.44
    """
    other = _non_carbonate_alkalinity(ph, cyanuric_acid, borates)
    if ph < _TA_ENDPOINT_PH:
        carbonate = 0.0
    else:
        carbonate = max(0.0, total_alkalinity - other) / _carbonate_charge(ph)

    # Start from what the model says about the current water, so adding nothing changes nothing
    target = carbonate * _carbonate_charge(ph) + other + alkalinity_added
    carbonate += carbonate_added
    cyanuric_acid += cyanuric_acid_added
    borates += borates_added

    # Alkalinity always rises with pH, so bisection finds the only solution
    low, high = _MIN_PH, _MAX_PH
    for _ in range(60):
        middle = (low + high) / 2
        alkalinity = carbonate * _carbonate_charge(middle) + _non_carbonate_alkalinity(
            middle, cyanuric_acid, borates
        )
        if alkalinity < target:
            low = middle
        else:
            high = middle
    return (low + high) / 2
