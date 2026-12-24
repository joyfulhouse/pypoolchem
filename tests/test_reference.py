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
    ValidationError,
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
    predict_effect,
)
from pypoolchem.chemistry.constants import get_cya_correction_factor
from pypoolchem.chemistry.factors import calculate_calcium_factor, calculate_tds_factor
from pypoolchem.chemistry.fc_cya import calculate_target_fc
from pypoolchem.dosing.calculator import calculate_water_replacement
from pypoolchem.dosing.chemicals import ACID_TYPES, CHEMICALS
from pypoolchem.effects.predictions import predict_multiple_effects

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
            (7.8, 7.5, 80, 0, ChemicalType.MURIATIC_ACID_14_5, 25.873),
            (7.8, 7.5, 80, 0, ChemicalType.MURIATIC_ACID_15_7, 23.858),
            (7.8, 7.5, 80, 0, ChemicalType.MURIATIC_ACID_20, 18.758),
            (7.8, 7.5, 80, 0, ChemicalType.MURIATIC_ACID_28_3, 13.254),
            (7.8, 7.5, 80, 0, ChemicalType.MURIATIC_ACID_34_6, 10.844),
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

    def test_low_ta_warning(self):
        """Acid doses warn when there is little alkalinity to buffer them."""
        low = calculate_ph_dose(7.8, 7.5, GALLONS, 20)
        assert low.amount > 0
        assert low.notes is not None
        assert "Raise TA first" in low.notes
        assert calculate_ph_dose(7.8, 7.5, GALLONS, 80).notes is None

    def test_borates_never_give_a_negative_dose(self):
        """Borates don't buffer at low pH, so they can't make a dose negative."""
        result = calculate_ph_dose(6.0, 6.5, GALLONS, 0, borates=100)
        assert result.amount > 0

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
            (ChemicalType.SODIUM_TETRABORATE_PENTAHYDRATE, 404.789, None, "252.6 fl oz"),
        ],
    )
    def test_matches_poolmath(self, chemical, oz, fl_oz_volume, acid):
        """Doses, volumes and acid requirements match PoolMath.

        PoolMath's tetraborate volume implies 1.8 g/ml, the density of solid crystal rather
        than granules, so the library gives no volume for it.
        """
        result = calculate_borate_dose(0, 30, GALLONS, chemical)
        assert result.amount == pytest.approx(oz, abs=0.01)
        if fl_oz_volume is None:
            assert result.amount_volume is None
            assert result.volume_unit is None
        else:
            assert result.amount_volume == pytest.approx(fl_oz_volume / 8, abs=0.01)
            assert result.volume_unit == "cups"
        if acid is None:
            assert result.notes is None
        else:
            assert result.notes is not None
            assert acid in result.notes


class TestStoichiometry:
    """Multipliers against molar masses. 1 oz in 1 gallon is 7489 ppm by weight."""

    @pytest.mark.parametrize(
        ("chemical", "ppm_per_gram_per_liter"),
        [
            (ChemicalType.BAKING_SODA, 1000 * 50.04 / 84.007),
            (ChemicalType.CALCIUM_CHLORIDE_DIHYDRATE, 1000 * 100.09 / 147.01),
            (ChemicalType.CALCIUM_CHLORIDE_ANHYDROUS, 1000 * 100.09 / 110.98),
            (ChemicalType.CYA_GRANULAR, 1000),
            (ChemicalType.POOL_SALT, 1000),
            (ChemicalType.BORAX_BORATE, 1000 * 4 * 10.81 / 381.37),
            (ChemicalType.BORIC_ACID, 1000 * 10.81 / 61.83),
            (ChemicalType.SODIUM_TETRABORATE_PENTAHYDRATE, 1000 * 4 * 10.81 / 291.3),
        ],
    )
    def test_multiplier(self, chemical, ppm_per_gram_per_liter):
        """Multipliers match the chemical formula (baking soda allows for purity)."""
        expected = ppm_per_gram_per_liter * 28.3495 / LITERS_PER_GALLON
        assert CHEMICALS[chemical].multiplier == pytest.approx(expected, rel=0.05)

    def test_doses(self):
        """Doses match PoolMath for a 15,000 gallon pool."""
        assert calculate_alkalinity_dose(60, 80, GALLONS).amount == pytest.approx(70.44)
        assert calculate_calcium_dose(200, 300, GALLONS).amount == pytest.approx(294.19)
        assert calculate_cya_dose(30, 50, GALLONS).amount == pytest.approx(40.06)
        liquid = calculate_cya_dose(30, 50, GALLONS, ChemicalType.CYA_LIQUID)
        assert liquid.amount == pytest.approx(103.81)
        salt = calculate_salt_dose(2800, 3200, GALLONS)
        assert (salt.amount, salt.unit) == (50.2, "lbs")

    @pytest.mark.parametrize(
        ("chemical", "fl_oz_per_oz"),
        [
            (ChemicalType.DICHLOR, 0.9351),
            (ChemicalType.CAL_HYPO_73, 0.9352),
            (ChemicalType.DRY_ACID, 0.6657),
            (ChemicalType.SODA_ASH, 0.8715),
            (ChemicalType.BORAX, 0.9586),
            (ChemicalType.CALCIUM_CHLORIDE_DIHYDRATE, 1.148),
            (ChemicalType.CALCIUM_CHLORIDE_ANHYDROUS, 0.7988),
            (ChemicalType.CYA_GRANULAR, 1.042),
        ],
    )
    def test_volume_factors(self, chemical, fl_oz_per_oz):
        """Volume conversions match PoolMath."""
        assert CHEMICALS[chemical].volume_factor == fl_oz_per_oz


class TestInputValidation:
    """Unusable readings never turn into a dose."""

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1.0])
    @pytest.mark.parametrize(
        "dose",
        [
            calculate_alkalinity_dose,
            calculate_borate_dose,
            calculate_calcium_dose,
            calculate_chlorine_dose,
            calculate_cya_dose,
            calculate_salt_dose,
        ],
    )
    def test_bad_values(self, dose, bad):
        """Bad readings, targets and volumes are rejected."""
        for args in ((bad, 50, GALLONS), (10, bad, GALLONS), (10, 50, bad), (10, 50, 0)):
            with pytest.raises(ValidationError):
                dose(*args)

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1.0])
    def test_bad_ph_dose_values(self, bad):
        """Bad pH dose inputs are rejected."""
        for args in ((bad, 7.5, GALLONS, 80), (7.8, bad, GALLONS, 80), (7.8, 7.5, GALLONS, bad)):
            with pytest.raises(ValidationError):
                calculate_ph_dose(*args)
        with pytest.raises(ValidationError):
            calculate_ph_dose(7.8, 7.5, GALLONS, 80, borates=bad)

    @pytest.mark.parametrize("bad", [0.0, 5.99, 9.01, 14.0, float("nan"), float("inf"), -1.0])
    def test_implausible_ph(self, bad):
        """A pH outside 6-9 is rejected everywhere it is used."""
        water = make_water(ph=bad) if 0 <= bad <= 14 else None
        readings = {"temperature_f": 84, "calcium_hardness": 300, "total_alkalinity": 80}
        calls = [
            lambda: calculate_ph_dose(bad, 7.5, GALLONS, 80),
            lambda: calculate_ph_dose(7.8, bad, GALLONS, 80),
            lambda: calculate_csi(ph=bad, **readings),
            lambda: calculate_lsi(ph=bad, **readings),
        ]
        if water is not None:
            calls += [
                lambda: calculate_csi(water),
                lambda: calculate_lsi(water),
                lambda: predict_effect(water, ACID, 10, GALLONS),
            ]
        for call in calls:
            with pytest.raises(ValidationError, match="must be between 6 and 9"):
                call()

    @pytest.mark.parametrize("ph", [6.0, 9.0])
    def test_ph_limits_are_allowed(self, ph):
        """The ends of the range still work."""
        water = make_water(ph=ph)
        assert calculate_ph_dose(ph, 7.5, GALLONS, 80).amount > 0
        assert predict_effect(water, ACID, 0, GALLONS).ph == ph
        for index in (calculate_csi, calculate_lsi):
            assert -2 < index(water) < 2

    @pytest.mark.parametrize("index", [calculate_csi, calculate_lsi])
    @pytest.mark.parametrize(
        ("name", "bad"),
        [
            ("temperature_f", 0),
            ("temperature_f", 121),
            ("temperature_f", float("nan")),
            ("calcium_hardness", -1),
            ("calcium_hardness", float("nan")),
            ("total_alkalinity", float("inf")),
            ("cyanuric_acid", -1),
        ],
    )
    def test_bad_index_readings(self, index, name, bad):
        """CSI and LSI reject other unusable readings."""
        readings = {
            "ph": 7.5,
            "temperature_f": 84,
            "calcium_hardness": 300,
            "total_alkalinity": 80,
            "cyanuric_acid": 50,
        }
        with pytest.raises(ValidationError):
            index(**(readings | {name: bad}))

    @pytest.mark.parametrize("name", ["salt", "borates"])
    def test_bad_csi_salt_and_borates(self, name):
        """CSI also rejects unusable salt and borate readings."""
        readings = {
            "ph": 7.5,
            "temperature_f": 84,
            "calcium_hardness": 300,
            "total_alkalinity": 80,
        }
        with pytest.raises(ValidationError):
            calculate_csi(**(readings | {name: float("nan")}))

    @pytest.mark.parametrize(
        "name",
        [
            "free_chlorine",
            "combined_chlorine",
            "total_alkalinity",
            "calcium_hardness",
            "cyanuric_acid",
            "salt",
            "borates",
            "tds",
        ],
    )
    def test_infinite_water_in_predictions(self, name):
        """Predictions reject infinite readings, which WaterChemistry allows."""
        with pytest.raises(ValidationError, match=name):
            predict_effect(make_water(**{name: float("inf")}), ACID, 10, GALLONS)

    def test_bad_water_replacement(self):
        """Unusable values are rejected for water replacement."""
        for args in ((float("nan"), 50), (80, -1), (80, 50, float("nan"))):
            with pytest.raises(ValidationError):
                calculate_water_replacement(*args)


class TestTargetFC:
    """FC targets from PoolMath's CalcSUG."""

    @pytest.mark.parametrize(
        ("cya", "is_swg", "expected"),
        [(30, False, (5, 6)), (50, False, (7, 8)), (70, True, (6, 10)), (0, False, (3, 3))],
    )
    def test_matches_poolmath(self, cya, is_swg, expected):
        """Target range matches PoolMath."""
        assert calculate_target_fc(cya, is_swg=is_swg) == expected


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

    def test_oval_side_order(self):
        """Swapping length and width doesn't change an oval pool."""
        volume = calculate_pool_volume(PoolShape.OVAL, 30, 15, 5)
        assert volume == pytest.approx(15025, abs=1)
        assert calculate_pool_volume(PoolShape.OVAL, 15, 30, 5) == volume

    @pytest.mark.parametrize(
        ("hardness", "factor"),
        [(100, 1.6), (150, 1.8), (200, 1.9), (300, 2.1), (400, 2.2), (800, 2.5), (1000, 2.6)],
    )
    def test_calcium_factor_table(self, hardness, factor):
        """Calcium factors match the published LSI table."""
        assert calculate_calcium_factor(hardness) == pytest.approx(factor, abs=0.05)

    def test_lsi_published_example(self):
        """pH 7.5, 84F, CH 200, TA 100 is the textbook example of balanced water.

        It uses 12.1, which is for about 500 ppm of dissolved solids.
        """
        lsi = calculate_lsi(
            ph=7.5, temperature_f=84, calcium_hardness=200, total_alkalinity=100, tds=500
        )
        assert lsi == pytest.approx(0, abs=0.01)

    @pytest.mark.parametrize(
        ("tds", "factor"),
        [(0, 12.10), (500, 12.10), (1000, 12.19), (2000, 12.29), (3000, 12.35), (4000, 12.41)],
    )
    def test_tds_factor_table(self, tds, factor):
        """TDS factors match the table published by Orenda.

        https://blog.orendatech.com/langelier-saturation-index
        """
        assert calculate_tds_factor(tds) == pytest.approx(factor, abs=0.02)

    @pytest.mark.parametrize(
        ("tds", "expected"),
        [(500, 0.22), (1000, 0.13), (2000, 0.03), (3000, -0.03), (4000, -0.08), (5000, -0.11)],
    )
    def test_lsi_matches_wojtowicz(self, tds, expected):
        """LSI agrees with the revised equation in Table 5 of Wojtowicz (1998).

        The table is for 84F. That equation has other temperature and calcium terms, so the
        difference is larger in cold water.
        """
        lsi = calculate_lsi(
            ph=7.5, temperature_f=84, calcium_hardness=300, total_alkalinity=100, tds=tds
        )
        assert lsi == pytest.approx(expected, abs=0.06)

    @pytest.mark.parametrize(
        ("ph", "low", "high"),
        [
            (7.0, 0.23, 0.24),
            (7.2, 0.27, 0.28),
            (7.4, 0.31, 0.31),
            (7.6, 0.33, 0.34),
            (7.8, 0.35, 0.35),
            (8.0, 0.36, 0.36),
            (8.2, 0.37, 0.37),
        ],
    )
    def test_cya_correction_table(self, ph, low, high):
        """CYA factors match published values, with a small known gap at pH 7.0.

        The range spans Orenda's table and Table 2 of Wojtowicz (1995), linked in
        docs/chemistry.md. Where they disagree, either is accepted.
        """
        gap = 0.01 if ph == 7.0 else 0
        assert low - gap - 1e-9 <= get_cya_correction_factor(ph) <= high + 1e-9

    def test_lsi_matches_orenda_app(self):
        """The Orenda app shows 0.02 for its published example."""
        lsi = calculate_lsi(
            ph=7.6,
            temperature_f=84,
            calcium_hardness=300,
            total_alkalinity=90,
            cyanuric_acid=60,
            tds=1000,
        )
        assert lsi == pytest.approx(0.02, abs=0.01)

    def test_lsi_counts_salt_as_tds(self):
        """Salt is part of TDS, so a salt reading alone lowers LSI."""
        salty = calculate_lsi(make_water(salt=3200))
        assert salty == calculate_lsi(make_water(tds=3200))
        assert salty == calculate_lsi(make_water(tds=3200, salt=1000))
        assert salty < calculate_lsi(make_water()) - 0.15

    @pytest.mark.parametrize("tds", [-1, float("nan"), float("inf")])
    def test_lsi_rejects_bad_tds(self, tds):
        """An unusable TDS reading is an error."""
        with pytest.raises(ValidationError):
            calculate_lsi(
                ph=7.5, temperature_f=84, calcium_hardness=300, total_alkalinity=80, tds=tds
            )

    def test_fill_water_above_target(self):
        """Replacing water can't get below the fill water level."""
        with pytest.raises(CalculationError):
            calculate_water_replacement(400, 200, fill_water_value=250)


class TestPredictions:
    """Predicted effects.

    The equilibrium values come from a separately written carbonate/borate/CYA solver
    (pK1 6.30, pK2 10.25, borate 9.11, CYA 6.83, no CO2 exchange).
    """

    # 30 ppm of borates in 15,000 gallons, and the acid the dosing note asks for
    BORAX = (ChemicalType.BORAX_BORATE, 529.87)
    TETRABORATE = (ChemicalType.SODIUM_TETRABORATE_PENTAHYDRATE, 404.79)
    BORAX_ACID = (ACID, 252.5)

    @pytest.mark.parametrize(
        ("additions", "expected"),
        [
            ([BORAX], 8.99),
            ([TETRABORATE], 8.99),
            ([BORAX, BORAX_ACID], 7.51),
            ([BORAX_ACID, BORAX], 7.51),
            ([(ChemicalType.SODA_ASH, 50)], 8.99),
            ([(ACID, 300)], 4.8),
            ([(ACID, 400), (ChemicalType.SODA_ASH, 200)], 6.35),
            ([(ChemicalType.SODA_ASH, 200), (ACID, 400)], 6.35),
        ],
    )
    def test_matches_equilibrium(self, additions, expected):
        """Predicted pH matches an independent equilibrium calculation."""
        after = predict_multiple_effects(make_water(cyanuric_acid=0), additions, GALLONS)
        assert after.ph == pytest.approx(expected, abs=0.1)

    def test_recommended_acid_after_borax_is_enough(self):
        """Following the borax note doesn't lead to another big acid dose."""
        additions = [self.BORAX, self.BORAX_ACID]
        after = predict_multiple_effects(make_water(), additions, GALLONS)
        assert after.ph == pytest.approx(7.5, abs=0.1)

    @pytest.mark.parametrize("ta", [60, 80, 100])
    @pytest.mark.parametrize("borates", [30, 50])
    def test_borax_and_acid_in_any_order(self, borates, ta):
        """Borax and its acid cancel out, even when the acid alone uses up all the TA."""
        water = make_water(total_alkalinity=ta, cyanuric_acid=30)
        borax = (ChemicalType.BORAX_BORATE, calculate_borate_dose(0, borates, GALLONS).amount)
        acid = (ACID, borax[1] * 0.4765)
        after = predict_multiple_effects(water, [acid, borax], GALLONS)
        assert after == predict_multiple_effects(water, [borax, acid], GALLONS)
        assert after.ph == pytest.approx(7.51, abs=0.06)

    def test_baking_soda_barely_raises_ph(self):
        """Baking soda adds as much carbonate as alkalinity, so pH stays below 8.3."""
        after = predict_effect(make_water(), ChemicalType.BAKING_SODA, 352, GALLONS)
        assert after.total_alkalinity == 180
        assert after.ph == pytest.approx(7.75, abs=0.15)

    def test_granular_and_liquid_cya(self):
        """CYA is an acid; liquid CYA is its sodium salt and doesn't lower pH."""
        water = make_water(cyanuric_acid=0)
        granular = predict_effect(water, ChemicalType.CYA_GRANULAR, 100, GALLONS)
        liquid = predict_effect(water, ChemicalType.CYA_LIQUID, 259.5, GALLONS)
        assert granular.cyanuric_acid == liquid.cyanuric_acid == 50
        assert granular.ph == pytest.approx(6.94, abs=0.05)
        assert liquid.ph == pytest.approx(7.73, abs=0.05)

    @pytest.mark.parametrize(
        "chemical", [ChemicalType.TRICHLOR, ChemicalType.DICHLOR, ChemicalType.CHLORINE_GAS]
    )
    def test_chlorine_acid_agrees_with_poolmath(self, chemical):
        """The acid from stoichiometry matches PoolMath's pH effect.

        Its muriatic acid effects (240.15 pH, 3911.47 TA) convert one to the other. About 80%
        of the CYA is ionized at pool pH, which PoolMath's pH effect includes.
        """
        effects = CHEMICALS[chemical].secondary_effects
        cya_acid = 0.8 * 50.045 / 129.07 * effects.get("cyanuric_acid", 0)
        acid = -effects["total_alkalinity"] + cya_acid
        assert acid == pytest.approx(-effects["ph"] * 3911.47 / 240.15, rel=0.05)

    @pytest.mark.parametrize("args", [(float("nan"), 15000), (-1, 15000), (8, 0), (8, -15000)])
    def test_bad_inputs(self, args):
        """Unusable amounts and volumes are rejected."""
        with pytest.raises(ValidationError):
            predict_effect(make_water(), ACID, *args)

    def test_nothing_added_changes_nothing(self):
        """Zero ounces leaves every value as it was."""
        water = make_water(borates=30)
        for chemical in CHEMICALS:
            assert predict_effect(water, chemical, 0, GALLONS) == water

    @given(
        current=st.floats(7.0, 8.2),
        target=st.floats(7.2, 7.8),
        ta=st.floats(60, 180),
        cya=st.sampled_from([0, 30, 50, 80]),
    )
    def test_ph_dose_is_close_to_target(self, current, target, ta, cya):
        """The recommended dose moves pH the right way and doesn't go far past the target.

        PoolMath's formula ignores CYA, so it can't agree exactly with the equilibrium.
        Big corrections fall short, which is safe: retest and dose again.
        """
        dose = calculate_ph_dose(current, target, GALLONS, ta)
        water = make_water(ph=current, total_alkalinity=ta, cyanuric_acid=cya)
        after = predict_effect(water, dose.chemical.chemical_type, dose.amount, GALLONS)
        direction = 1 if target > current else -1
        overshoot = (after.ph - target) * direction
        progress = (after.ph - current) * direction
        assert overshoot <= 0.3
        assert progress >= 0.4 * abs(target - current) - 0.02

    @pytest.mark.parametrize("chemical", sorted(ACID_TYPES))
    def test_acid_lowers_ph_and_ta(self, chemical):
        """Acids lower both pH and TA."""
        after = predict_effect(make_water(), chemical, 20, GALLONS)
        assert after.ph < 7.5
        assert after.total_alkalinity < 80

    def test_acid_in_unbuffered_water(self):
        """Without alkalinity, a little acid is predicted to lower pH a lot."""
        water = make_water(total_alkalinity=0, cyanuric_acid=0, ph=7)
        assert predict_effect(water, ACID, 16, GALLONS).ph < 4.5

    @pytest.mark.parametrize(
        ("chemical", "ph", "cya"),
        [(ChemicalType.TRICHLOR, 7.3, 52), (ChemicalType.DICHLOR, 7.41, 52)],
    )
    def test_stabilized_chlorine(self, chemical, ph, cya):
        """8 oz lowers pH and raises CYA by about what PoolMath's effects calculator shows."""
        after = predict_effect(make_water(), chemical, 8, GALLONS)
        assert after.ph == pytest.approx(ph, abs=0.05)
        assert after.cyanuric_acid == cya

    @pytest.mark.parametrize(("tds", "salt"), [(4000, 3000), (1000, 0), (1000, 3200)])
    def test_added_salt_raises_tds(self, tds, salt):
        """Salt is part of TDS, so adding salt raises both and lowers LSI."""
        water = make_water(tds=tds, salt=salt)
        after = predict_effect(water, ChemicalType.POOL_SALT, 1600, GALLONS)
        # 100 lb in 15,000 gallons (125,000 lb of water) is about 800 ppm
        assert after.salt - water.salt == pytest.approx(800, abs=5)
        assert after.tds - water.tds == after.salt - water.salt
        assert calculate_lsi(after) < calculate_lsi(water) - 0.02

    def test_tds_unchanged_without_salt(self):
        """Chemicals that add no salt leave TDS exactly as it was."""
        assert predict_effect(make_water(tds=1234.5), ACID, 16, GALLONS).tds == 1234.5

    def test_bleach_salt(self):
        """A gallon of 12.5% chlorine adds about 1.6 ppm salt per ppm FC."""
        after = predict_effect(make_water(), ChemicalType.BLEACH_12_5, 128, 10000)
        assert after.salt == pytest.approx(21, abs=1)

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
