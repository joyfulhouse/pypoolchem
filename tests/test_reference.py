"""Check doses against the PoolMath web calculator and basic chemistry.

The PoolMath numbers were produced by running the CalcPH, CalcFC, CalcBOR and CalcSZ functions
from https://www.troublefreepool.com/calc.html (2026-12-23) for a 15,000 gallon pool,
without its display rounding.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from pypoolchem import (
    CalculationError,
    ChemicalType,
    PoolShape,
    WaterChemistry,
    calculate_alkalinity_dose,
    calculate_borate_dose,
    calculate_chlorine_dose,
    calculate_lsi,
    calculate_ph_dose,
    calculate_pool_volume,
    predict_effect,
)
from pypoolchem.chemistry.factors import calculate_calcium_factor
from pypoolchem.dosing.calculator import calculate_water_replacement
from pypoolchem.dosing.chemicals import ACID_TYPES, CHEMICALS

GALLONS = 15000
LITERS_PER_GALLON = 3.78541
ACID = ChemicalType.MURIATIC_ACID_31_45


def make_water(**kwargs: float) -> WaterChemistry:
    """Create typical pool water, with overrides."""
    values: dict[str, float] = {
        "ph": 7.5,
        "temperature_f": 84,
        "free_chlorine": 2,
        "calcium_hardness": 300,
        "total_alkalinity": 80,
        "cyanuric_acid": 50,
    }
    return WaterChemistry(**(values | kwargs))


class TestPHDoseReference:
    """pH doses."""

    @pytest.mark.parametrize(
        ("current", "target", "ta", "borates", "chemical", "expected"),
        [
            (7.8, 7.5, 80, 0, ACID, 11.929),
            (8.2, 7.5, 100, 0, ACID, 25.341),
            (7.8, 7.5, 80, 50, ACID, 33.53),
            (7.8, 7.5, 80, 0, ChemicalType.DRY_ACID, 16.035),
            (7.2, 7.5, 80, 0, ChemicalType.SODA_ASH, 22.138),
            (7.2, 7.5, 80, 0, ChemicalType.BORAX, 43.991),
            (7.0, 7.4, 60, 30, ChemicalType.SODA_ASH, 36.846),
        ],
    )
    def test_matches_poolmath(self, current, target, ta, borates, chemical, expected):
        """Doses match PoolMath."""
        result = calculate_ph_dose(
            current, target, GALLONS, ta, borates=borates, chemical_type=chemical
        )
        assert result.amount == pytest.approx(expected, abs=0.01)

    @pytest.mark.parametrize(
        ("current", "target", "ta"), [(7.8, 7.5, 80), (7.8, 7.5, 120), (8.2, 7.5, 100)]
    )
    def test_agrees_with_carbonate_chemistry(self, current, target, ta):
        """The empirical formula is close to a carbonate equilibrium calculation."""

        def alkalinity_per_carbon(ph: float) -> float:
            h, k1, k2 = 10**-ph, 10**-6.30, 10**-10.25
            return (k1 * h + 2 * k1 * k2) / (h * h + k1 * h + k1 * k2)

        alkalinity = ta / 50045  # eq/L
        carbon = alkalinity / alkalinity_per_carbon(current)
        acid = (alkalinity - carbon * alkalinity_per_carbon(target)) * GALLONS * LITERS_PER_GALLON
        acid_per_fl_oz = 29.5735 * 1.16 * 0.3145 / 36.461
        result = calculate_ph_dose(current, target, GALLONS, ta)
        assert result.amount == pytest.approx(acid / acid_per_fl_oz, rel=0.25)

    def test_temperature_has_no_effect(self):
        """The dose does not depend on temperature."""
        doses = {
            calculate_ph_dose(7.8, 7.5, GALLONS, 80, temperature_f=t).amount for t in (50, 80, 104)
        }
        assert len(doses) == 1

    @pytest.mark.parametrize("chemical", sorted(ACID_TYPES))
    def test_no_acid_when_ph_is_low(self, chemical):
        """Acid is never suggested when pH is below target."""
        result = calculate_ph_dose(7.2, 7.5, GALLONS, 80, chemical_type=chemical)
        assert result.amount == 0
        assert result.notes is not None
        assert "below target" in result.notes

    @pytest.mark.parametrize("chemical", [ChemicalType.SODA_ASH, ChemicalType.BORAX])
    def test_no_base_when_ph_is_high(self, chemical):
        """Soda ash and borax are never suggested when pH is above target."""
        result = calculate_ph_dose(7.8, 7.5, GALLONS, 80, chemical_type=chemical)
        assert result.amount == 0
        assert result.notes is not None
        assert "above target" in result.notes

    def test_forced_direction_cannot_reverse_dose(self):
        """raise_ph can't produce a dose in the wrong direction."""
        assert calculate_ph_dose(7.2, 7.5, GALLONS, 80, raise_ph=False).amount == 0
        assert calculate_ph_dose(7.8, 7.5, GALLONS, 80, raise_ph=True).amount == 0

    def test_rejects_other_chemicals(self):
        """Chemicals that don't adjust pH are rejected."""
        with pytest.raises(CalculationError):
            calculate_ph_dose(7.8, 7.5, GALLONS, 80, chemical_type=ChemicalType.BLEACH_10)


class TestChlorineReference:
    """Chlorine doses for +3 ppm."""

    @pytest.mark.parametrize(
        ("chemical", "expected"),
        [
            (ChemicalType.BLEACH_6, 93.533),
            (ChemicalType.BLEACH_8_25, 66.629),
            (ChemicalType.BLEACH_10, 57.56),
            (ChemicalType.BLEACH_12_5, 46.017),
            (ChemicalType.TRICHLOR, 6.565),
            (ChemicalType.DICHLOR, 10.846),
            (ChemicalType.CAL_HYPO_48, 12.621),
            (ChemicalType.CAL_HYPO_53, 11.43),
            (ChemicalType.CAL_HYPO_65, 9.32),
            (ChemicalType.CAL_HYPO_73, 8.299),
            (ChemicalType.LITHIUM_HYPO, 17.062),
            (ChemicalType.CHLORINE_GAS, 6.008),
        ],
    )
    def test_matches_poolmath(self, chemical, expected):
        """Doses match PoolMath."""
        result = calculate_chlorine_dose(2, 5, GALLONS, chemical)
        assert result.amount == pytest.approx(expected, abs=0.01)

    def test_trade_percent_definition(self):
        """12.5% trade chlorine is 125 g/L, so a gallon in 10,000 gallons adds 12.5 ppm."""
        assert calculate_chlorine_dose(0, 12.5, 10000).amount == pytest.approx(128, rel=0.01)


class TestBorateReference:
    """Borate doses for +30 ppm."""

    @pytest.mark.parametrize(
        ("chemical", "oz", "fl_oz_volume", "acid"),
        [
            (ChemicalType.BORAX_BORATE, 529.866, 507.93, "252.5 fl oz"),
            (ChemicalType.BORIC_ACID, 343.637, 369.41, None),
            (ChemicalType.SODIUM_TETRABORATE_PENTAHYDRATE, 404.789, 214.376, "252.6 fl oz"),
        ],
    )
    def test_matches_poolmath(self, chemical, oz, fl_oz_volume, acid):
        """Doses, volumes and acid requirements match PoolMath."""
        result = calculate_borate_dose(0, 30, GALLONS, chemical)
        assert result.amount == pytest.approx(oz, abs=0.01)
        assert result.amount_volume == pytest.approx(fl_oz_volume / 8, abs=0.01)
        assert result.volume_unit == "cups"
        if acid is None:
            assert result.notes is None
        else:
            assert result.notes is not None
            assert acid in result.notes


class TestOtherReferences:
    """Volume, LSI and water replacement."""

    def test_baking_soda_cups(self):
        """A pound of baking soda is about 1.6 cups, not 13."""
        result = calculate_alkalinity_dose(60, 80, GALLONS)
        assert result.amount_volume is not None
        assert result.amount_volume / (result.amount / 16) == pytest.approx(1.6, abs=0.01)

    def test_round_pool(self):
        """Round pool volume matches PoolMath."""
        assert calculate_pool_volume(PoolShape.ROUND, 18, 18, 4) == pytest.approx(7614.2, abs=0.1)

    @pytest.mark.parametrize(
        ("hardness", "factor"),
        [(100, 1.6), (150, 1.8), (200, 1.9), (300, 2.1), (400, 2.2), (800, 2.5), (1000, 2.6)],
    )
    def test_calcium_factor_table(self, hardness, factor):
        """Calcium factors match the published LSI table."""
        assert calculate_calcium_factor(hardness) == pytest.approx(factor, abs=0.05)

    def test_lsi_published_example(self):
        """pH 7.5, 84F, CH 200, TA 100 is the textbook example of balanced water."""
        lsi = calculate_lsi(ph=7.5, temperature_f=84, calcium_hardness=200, total_alkalinity=100)
        assert lsi == pytest.approx(0, abs=0.01)

    def test_fill_water_above_target(self):
        """Replacing water can't get below the fill water level."""
        with pytest.raises(CalculationError):
            calculate_water_replacement(400, 200, fill_water_value=250)


class TestPredictions:
    """Predicted effects."""

    @given(
        current=st.floats(7.0, 8.2),
        target=st.floats(7.2, 7.8),
        ta=st.floats(50, 180),
        borates=st.sampled_from([0, 30, 50]),
    )
    def test_ph_dose_reaches_target(self, current, target, ta, borates):
        """The recommended dose gets close to the target pH and doesn't overshoot it.

        PoolMath's dose uses the buffering at the midpoint pH, so big changes land short.
        """
        dose = calculate_ph_dose(current, target, GALLONS, ta, borates=borates)
        water = make_water(ph=current, total_alkalinity=ta, borates=borates)
        after = predict_effect(water, dose.chemical.chemical_type, dose.amount, GALLONS)
        change = abs(target - current)
        progress = abs(after.ph - current)
        assert progress <= change + 0.02
        assert progress >= 0.75 * change - 0.02

    @pytest.mark.parametrize("chemical", sorted(ACID_TYPES))
    def test_acid_lowers_ph_and_ta(self, chemical):
        """Acids lower both pH and TA."""
        after = predict_effect(make_water(), chemical, 20, GALLONS)
        assert after.ph < 7.5
        assert after.total_alkalinity < 80

    def test_acid_overdose_is_not_hidden(self):
        """Using up all alkalinity is predicted as strongly acidic water."""
        after = predict_effect(make_water(), ACID, 320, GALLONS)
        assert after.total_alkalinity == 0
        assert after.ph <= 4.5

    @pytest.mark.parametrize(
        "chemical", [c for c, d in CHEMICALS.items() if d.affects == "free_chlorine"]
    )
    def test_chlorine_dose_reaches_target(self, chemical):
        """Adding the recommended chlorine dose is predicted to reach the target."""
        dose = calculate_chlorine_dose(2, 5, GALLONS, chemical)
        after = predict_effect(make_water(), chemical, dose.amount, GALLONS)
        assert after.free_chlorine == pytest.approx(5, abs=0.05)

    def test_calcium_from_cal_hypo_is_stoichiometric(self):
        """Ca(OCl)2 adds one CaCO3 equivalent for every two Cl2."""
        for chemical in (
            ChemicalType.CAL_HYPO_48,
            ChemicalType.CAL_HYPO_53,
            ChemicalType.CAL_HYPO_65,
            ChemicalType.CAL_HYPO_73,
        ):
            data = CHEMICALS[chemical]
            ratio = data.secondary_effects["calcium_hardness"] / data.multiplier
            assert ratio == pytest.approx(100.09 / (2 * 70.906), rel=0.01)
