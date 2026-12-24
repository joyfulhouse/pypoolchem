"""Tests for the global configuration."""

import json
from collections.abc import Callable, Iterator

import pydantic
import pytest

from pypoolchem import (
    ChemicalType,
    Pool,
    PoolShape,
    PyPoolChemConfig,
    WaterChemistry,
    calculate_alkalinity_dose,
    calculate_borate_dose,
    calculate_calcium_dose,
    calculate_chlorine_dose,
    calculate_csi,
    calculate_cya_dose,
    calculate_lsi,
    calculate_ph_dose,
    calculate_pool_volume,
    calculate_salt_dose,
    get_config,
    predict_effect,
    reset_config,
    set_config,
    update_config,
)
from pypoolchem.chemistry import constants
from pypoolchem.chemistry.factors import calculate_temperature_factor
from pypoolchem.utils.conversions import (
    fl_oz_to_ml,
    gallons_to_liters,
    grams_to_oz,
    liters_to_gallons,
    ml_to_fl_oz,
    oz_to_grams,
)

WATER = WaterChemistry(
    ph=7.5,
    temperature_f=80,
    free_chlorine=3,
    calcium_hardness=300,
    total_alkalinity=100,
    cyanuric_acid=50,
    salt=3200,
    borates=30,
)


def csi() -> float:
    """Calculate CSI for the test water."""
    return calculate_csi(WATER)


def lsi() -> float:
    """Calculate LSI for the test water."""
    return calculate_lsi(WATER)


# Which result each setting affects. Tables are changed by raising every factor.
USES: dict[str, list[Callable[[], float]]] = {
    "lsi_constant": [lsi],
    "temperature_factors": [lsi],
    "cya_correction_factors": [lsi],
    "csi_ph_constant": [csi],
    "csi_final_constant": [csi],
    "csi_temp_numerator": [csi],
    "csi_ionic_coefficient": [csi],
    "csi_ionic_denominator_coefficient": [csi],
    "cya_coefficient": [csi],
    "cya_ph_constant": [csi],
    "borate_coefficient": [csi],
    "borate_ph_constant": [csi],
    "ionic_ch_coefficient": [csi],
    "ionic_ta_coefficient": [csi],
    "ionic_divisor": [csi],
    "ionic_nacl_divisor": [csi],
    "ch_to_nacl_ratio": [csi],
    "gallons_to_liters": [
        lambda: gallons_to_liters(100),
        lambda: liters_to_gallons(100),
        lambda: Pool(volume_gallons=100).volume_liters,
    ],
    "cubic_feet_to_gallons": [
        lambda: calculate_pool_volume(PoolShape.RECTANGULAR, 30, 15, 5),
    ],
    "oz_to_grams": [lambda: oz_to_grams(100), lambda: grams_to_oz(100)],
    "fl_oz_to_ml": [lambda: fl_oz_to_ml(100), lambda: ml_to_fl_oz(100)],
}


@pytest.fixture(autouse=True)
def _default_config() -> Iterator[None]:
    """Start and end every test with the default configuration."""
    reset_config()
    yield
    reset_config()


def changed(name: str) -> float | dict[float, float]:
    """Get a value for a setting that differs from its default."""
    value = getattr(get_config(), name)
    if isinstance(value, dict):
        return {key: factor + 0.1 for key, factor in value.items()}
    return value * 1.05


class TestConfigIsUsed:
    """Calculations use the configuration."""

    def test_every_setting_is_covered(self):
        """A new setting must be added to USES, so it can't be left unconnected."""
        assert set(USES) == set(PyPoolChemConfig.model_fields)

    @pytest.mark.parametrize("name", USES)
    def test_setting_changes_result(self, name):
        """Changing a setting changes the results that depend on it, and reset undoes it."""
        before = [result() for result in USES[name]]
        update_config(**{name: changed(name)})
        for result, old in zip(USES[name], before, strict=True):
            assert result() != pytest.approx(old, abs=1e-5)
        reset_config()
        assert [result() for result in USES[name]] == before

    def test_lsi_constant_amount(self):
        """Raising the LSI constant lowers LSI by the same amount."""
        before = lsi()
        update_config(lsi_constant=12.14)
        assert lsi() == pytest.approx(before - 0.04)

    def test_set_config_table(self):
        """A temperature added to a copy of the table is used after set_config."""
        config = get_config()
        config.temperature_factors[90] = 0.75
        assert calculate_temperature_factor(90) == pytest.approx(0.76)
        set_config(config)
        assert calculate_temperature_factor(90) == 0.75

    def test_doses_and_predictions_do_not_use_config(self):
        """No setting changes a dose or a prediction."""

        def results() -> tuple[object, ...]:
            return (
                calculate_ph_dose(7.8, 7.5, 15000, 80, borates=30),
                calculate_ph_dose(7.2, 7.5, 15000, 80, borates=30),
                calculate_chlorine_dose(2, 6, 15000),
                calculate_alkalinity_dose(60, 80, 15000),
                calculate_calcium_dose(200, 300, 15000),
                calculate_cya_dose(30, 50, 15000),
                calculate_salt_dose(1000, 3200, 15000),
                calculate_borate_dose(0, 30, 15000),
                *(predict_effect(WATER, chemical, 16, 15000) for chemical in ChemicalType),
            )

        before = results()
        for name in USES:
            update_config(**{name: changed(name)})
        assert results() == before


class TestConfigValues:
    """Defaults and validation."""

    def test_defaults_are_the_library_constants(self):
        """The temperature table has 46F for 0.2, as Orenda publishes it.

        https://blog.orendatech.com/langelier-saturation-index
        """
        config = PyPoolChemConfig()
        assert config.temperature_factors == constants.TEMPERATURE_FACTOR_TABLE
        assert config.temperature_factors[46] == 0.2
        assert config.cya_correction_factors == constants.CYA_CORRECTION_TABLE
        assert config.lsi_constant == constants.LSI_CONSTANT

    @pytest.mark.parametrize(
        "values",
        [
            {"lsi_constnat": 12.14},
            {"lsi_constant": "high"},
            {"lsi_constant": float("nan")},
            {"ionic_divisor": 0},
            {"gallons_to_liters": -1},
            {"cya_ph_constant": 500},
            {"temperature_factors": {}},
            {"temperature_factors": {80: float("inf")}},
        ],
    )
    def test_bad_values_change_nothing(self, values):
        """Unknown names and unusable values raise, without a partial update."""
        with pytest.raises(pydantic.ValidationError):
            update_config(csi_ph_constant=11, **values)
        with pytest.raises(pydantic.ValidationError):
            PyPoolChemConfig(**values)
        assert get_config() == PyPoolChemConfig()

    def test_set_config_checks_tables(self):
        """set_config rejects a table that was emptied after it was created."""
        config = get_config()
        config.temperature_factors.clear()
        with pytest.raises(pydantic.ValidationError):
            set_config(config)
        assert get_config() == PyPoolChemConfig()

    def test_changing_a_copy_has_no_effect(self):
        """Only set_config and update_config apply changes."""
        config = get_config()
        table = dict(config.temperature_factors)
        update_config(temperature_factors=table)
        table[80] = 5
        config.temperature_factors[80] = 5
        assert get_config() == PyPoolChemConfig()

    def test_json_round_trip(self):
        """A configuration saved as JSON loads unchanged."""
        update_config(lsi_constant=12.14)
        config = get_config()
        assert PyPoolChemConfig(**json.loads(json.dumps(config.model_dump()))) == config
