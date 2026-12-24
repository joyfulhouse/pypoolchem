"""Configuration for pypoolchem library.

This module provides a way to customize the library's behavior without
modifying source code. Users can override the constants behind CSI, LSI, their
factors and the unit conversions. Chemical doses and predictions don't use it.

Example:
    >>> from pypoolchem.config import get_config, set_config, PyPoolChemConfig
    >>> config = get_config()
    >>> # Customize temperature factor table
    >>> config.temperature_factors[90] = 0.75
    >>> set_config(config)

    >>> # Or create a completely new config
    >>> custom_config = PyPoolChemConfig(
    ...     lsi_constant=12.14,  # Different LSI constant
    ... )
    >>> set_config(custom_config)

    >>> # Reset to defaults
    >>> from pypoolchem.config import reset_config
    >>> reset_config()
"""

from copy import deepcopy

from pydantic import BaseModel, ConfigDict, Field

from pypoolchem.chemistry import constants


class PyPoolChemConfig(BaseModel):
    """Global configuration for pypoolchem calculations.

    All values have sensible defaults based on TroubleFreePool formulas.
    Override individual values as needed for your use case.

    Attributes:
        lsi_constant: Constant subtracted in LSI formula up to 500 ppm TDS (default 12.1).
            The TDS correction for higher levels is added to it.
        csi_ph_constant: pH constant for CSI formula (default 11.677).
        csi_final_constant: Final additive constant for CSI (default 4.7375).
        csi_temp_numerator: Temperature numerator for CSI (default 1412.5).
        csi_ionic_coefficient: Ionic strength coefficient (default 2.56).
        cya_coefficient: CYA correction coefficient (default 0.38772).
        cya_ph_constant: CYA pH constant (default 6.83).
        borate_coefficient: Borate correction coefficient (default 4.63).
        borate_ph_constant: Borate pH constant (default 9.11).
        temperature_factors: Temperature to factor mapping for LSI.
    """

    # LSI constants
    lsi_constant: float = Field(
        default=constants.LSI_CONSTANT, description="LSI subtraction constant"
    )

    # CSI constants
    csi_ph_constant: float = Field(default=constants.CSI_PH_CONSTANT, description="CSI pH constant")
    csi_final_constant: float = Field(
        default=constants.CSI_FINAL_CONSTANT, description="CSI final constant"
    )
    csi_temp_numerator: float = Field(
        default=constants.CSI_TEMP_NUMERATOR, description="CSI temperature numerator"
    )
    csi_ionic_coefficient: float = Field(
        default=constants.CSI_IONIC_COEFFICIENT, ge=0, description="Ionic strength coefficient"
    )
    csi_ionic_denominator_coefficient: float = Field(
        default=constants.CSI_IONIC_DENOMINATOR_COEFFICIENT,
        ge=0,
        description="Ionic denominator coefficient",
    )

    # Carbonate alkalinity correction constants
    cya_coefficient: float = Field(
        default=constants.CYA_COEFFICIENT, ge=0, description="CYA correction coefficient"
    )
    cya_ph_constant: float = Field(
        default=constants.CYA_PH_CONSTANT, ge=0, le=14, description="CYA pH constant"
    )
    borate_coefficient: float = Field(
        default=constants.BORATE_COEFFICIENT, ge=0, description="Borate correction coefficient"
    )
    borate_ph_constant: float = Field(
        default=constants.BORATE_PH_CONSTANT, ge=0, le=14, description="Borate pH constant"
    )

    # Ionic strength constants
    ionic_ch_coefficient: float = Field(
        default=constants.IONIC_CH_COEFFICIENT, ge=0, description="CH coefficient for ionic"
    )
    ionic_ta_coefficient: float = Field(
        default=constants.IONIC_TA_COEFFICIENT, ge=0, description="TA coefficient for ionic"
    )
    ionic_divisor: float = Field(
        default=constants.IONIC_DIVISOR, gt=0, description="Ionic strength divisor"
    )
    ionic_nacl_divisor: float = Field(
        default=constants.IONIC_NACL_DIVISOR, gt=0, description="NaCl divisor"
    )
    ch_to_nacl_ratio: float = Field(
        default=constants.CH_TO_NACL_RATIO, ge=0, description="CH to NaCl binding ratio"
    )

    # Temperature factor lookup table (Fahrenheit -> factor)
    temperature_factors: dict[int, float] = Field(
        default_factory=lambda: dict(constants.TEMPERATURE_FACTOR_TABLE),
        min_length=1,
        description="Temperature (°F) to factor mapping for LSI",
    )

    # CYA correction factors by pH (for LSI)
    cya_correction_factors: dict[float, float] = Field(
        default_factory=lambda: dict(constants.CYA_CORRECTION_TABLE),
        min_length=1,
        description="pH to CYA correction factor mapping",
    )

    # Unit conversions
    gallons_to_liters: float = Field(
        default=constants.GALLONS_TO_LITERS, gt=0, description="Gallons to liters"
    )
    cubic_feet_to_gallons: float = Field(
        default=constants.CUBIC_FEET_TO_GALLONS, gt=0, description="Cubic feet to gallons"
    )
    oz_to_grams: float = Field(default=constants.OZ_TO_GRAMS, gt=0, description="Ounces to grams")
    fl_oz_to_ml: float = Field(
        default=constants.FL_OZ_TO_ML, gt=0, description="Fluid ounces to milliliters"
    )

    model_config = ConfigDict(validate_assignment=True, extra="forbid", allow_inf_nan=False)


# Global configuration instance. Always replaced, never changed in place.
_config = PyPoolChemConfig()


def active_config() -> PyPoolChemConfig:
    """Get the configuration that calculations use, without copying it.

    For use inside the library. Do not change the result.

    Returns:
        The active PyPoolChemConfig instance.
    """
    return _config


def get_config() -> PyPoolChemConfig:
    """Get the current configuration.

    Returns a copy to prevent accidental modification.
    Use set_config() to apply changes.

    Returns:
        Current PyPoolChemConfig instance.

    Example:
        >>> config = get_config()
        >>> print(f"LSI constant: {config.lsi_constant}")
        LSI constant: 12.1
    """
    return deepcopy(_config)


def set_config(config: PyPoolChemConfig) -> None:
    """Set the global configuration.

    Args:
        config: New configuration to use.

    Raises:
        pydantic.ValidationError: If a value is not usable. The configuration stays as it was.

    Example:
        >>> config = get_config()
        >>> config.lsi_constant = 12.14
        >>> set_config(config)
    """
    global _config
    # Validate again, because changes inside the tables are not checked when they are made
    _config = PyPoolChemConfig.model_validate(config.model_dump())


def reset_config() -> None:
    """Reset configuration to defaults.

    Example:
        >>> reset_config()
        >>> config = get_config()
        >>> config.lsi_constant
        12.1
    """
    global _config
    _config = PyPoolChemConfig()


def update_config(**kwargs: float | dict[int, float] | dict[float, float]) -> None:
    """Update specific configuration values.

    Args:
        **kwargs: Configuration values to update.

    Raises:
        pydantic.ValidationError: If a name is unknown or a value is not usable. The
            configuration stays as it was.

    Example:
        >>> update_config(lsi_constant=12.14)
        >>> get_config().lsi_constant
        12.14
    """
    global _config
    _config = PyPoolChemConfig.model_validate(_config.model_dump() | kwargs)
