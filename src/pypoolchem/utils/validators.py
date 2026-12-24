"""Input validation helpers."""

import math

from pypoolchem.exceptions import ValidationError

# PoolMath's CSI calculator rejects pH outside this range, and the pH dosing formula is not
# meaningful there: https://www.troublefreepool.com/calc.html
MIN_PH = 6.0
MAX_PH = 9.0

# Same limits as WaterChemistry
MIN_TEMPERATURE_F = 32.0
MAX_TEMPERATURE_F = 120.0


def validate_ph(**values: float) -> None:
    """Reject pH values that these formulas can't handle.

    Pool water is almost never outside 6-9, so such a value usually means a faulty sensor.
    Many read 0.0 when the pump is off.

    Args:
        **values: pH values by name.

    Raises:
        ValidationError: If a value is NaN or outside 6-9.
    """
    for name, value in values.items():
        if not MIN_PH <= value <= MAX_PH:
            raise ValidationError(
                f"{name} must be between {MIN_PH:g} and {MAX_PH:g}, got {value}. "
                "Check the reading or the sensor."
            )


def validate_temperature(temperature_f: float) -> None:
    """Reject water temperatures outside 32-120 F.

    Args:
        temperature_f: Water temperature in Fahrenheit.

    Raises:
        ValidationError: If the value is NaN or out of range.
    """
    if not MIN_TEMPERATURE_F <= temperature_f <= MAX_TEMPERATURE_F:
        raise ValidationError(
            f"temperature_f must be between {MIN_TEMPERATURE_F:g} and {MAX_TEMPERATURE_F:g}, "
            f"got {temperature_f}"
        )


def validate_non_negative(**values: float) -> None:
    """Reject values that are negative, NaN or infinite.

    Args:
        **values: Readings, targets or amounts by name.

    Raises:
        ValidationError: If a value is out of range.
    """
    for name, value in values.items():
        if not math.isfinite(value) or value < 0:
            raise ValidationError(f"{name} must be 0 or greater, got {value}")


def validate_inputs(pool_gallons: float, **values: float) -> None:
    """Reject numbers that can't be real, so they never turn into advice.

    Args:
        pool_gallons: Pool volume in US gallons. Must be above 0.
        **values: Readings, targets or amounts by name. Must be finite and not negative.

    Raises:
        ValidationError: If a value is out of range.
    """
    if not math.isfinite(pool_gallons) or pool_gallons <= 0:
        raise ValidationError(f"pool_gallons must be greater than 0, got {pool_gallons}")
    validate_non_negative(**values)
