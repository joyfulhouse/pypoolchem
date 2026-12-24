"""Input validation helpers."""

import math

from pypoolchem.exceptions import ValidationError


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
    for name, value in values.items():
        if not math.isfinite(value) or value < 0:
            raise ValidationError(f"{name} must be 0 or greater, got {value}")
