"""Chemical definitions and properties for pool dosing calculations.

All multipliers are derived from the TroubleFreePool PoolMath calculator.
Formula: dose_oz = (target - current) * pool_gallons / multiplier
"""

from enum import StrEnum

from pydantic import BaseModel, Field

from pypoolchem.chemistry.constants import CYA_COEFFICIENT
from pypoolchem.exceptions import ChemicalNotFoundError


class ChemicalType(StrEnum):
    """Type of pool chemical."""

    # Chlorine sources
    BLEACH_6 = "bleach_6"
    BLEACH_8_25 = "bleach_8.25"
    BLEACH_10 = "bleach_10"
    BLEACH_12_5 = "bleach_12.5"
    TRICHLOR = "trichlor"
    DICHLOR = "dichlor"
    CAL_HYPO_48 = "cal_hypo_48"
    CAL_HYPO_53 = "cal_hypo_53"
    CAL_HYPO_65 = "cal_hypo_65"
    CAL_HYPO_73 = "cal_hypo_73"
    LITHIUM_HYPO = "lithium_hypo"
    CHLORINE_GAS = "chlorine_gas"

    # pH adjustment
    MURIATIC_ACID_14_5 = "muriatic_acid_14.5"
    MURIATIC_ACID_15_7 = "muriatic_acid_15.7"
    MURIATIC_ACID_20 = "muriatic_acid_20"
    MURIATIC_ACID_28_3 = "muriatic_acid_28.3"
    MURIATIC_ACID_31_45 = "muriatic_acid_31.45"
    MURIATIC_ACID_34_6 = "muriatic_acid_34.6"
    DRY_ACID = "dry_acid"
    SODA_ASH = "soda_ash"
    BORAX = "borax"

    # Alkalinity
    BAKING_SODA = "baking_soda"

    # Calcium
    CALCIUM_CHLORIDE_ANHYDROUS = "calcium_chloride_anhydrous"
    CALCIUM_CHLORIDE_DIHYDRATE = "calcium_chloride_dihydrate"

    # Stabilizer
    CYA_GRANULAR = "cya_granular"
    CYA_LIQUID = "cya_liquid"

    # Salt
    POOL_SALT = "pool_salt"

    # Borates
    BORAX_BORATE = "borax_borate"
    BORIC_ACID = "boric_acid"
    SODIUM_TETRABORATE_PENTAHYDRATE = "sodium_tetraborate_pentahydrate"


class Chemical(BaseModel, frozen=True):
    """Definition of a pool chemical with dosing properties.

    Attributes:
        chemical_type: The type identifier for this chemical.
        name: Human-readable name.
        multiplier: Dosing multiplier for primary effect.
        unit: Unit of measurement (oz, fl_oz, lbs).
        volume_factor: US fluid ounces by volume per ounce of weight (if applicable).
        affects: What parameter this chemical primarily affects.
        secondary_effects: Dictionary of secondary effects {parameter: multiplier}.
            The "ph" values are PoolMath's, for reference. Predictions calculate pH from
            the water's buffering instead.
    """

    chemical_type: ChemicalType
    name: str
    multiplier: float = Field(description="Primary effect multiplier")
    unit: str = Field(default="oz", description="Unit of measurement")
    volume_factor: float | None = Field(
        default=None,
        description="US fluid ounces by volume per ounce of weight",
    )
    affects: str = Field(description="Primary parameter affected")
    secondary_effects: dict[str, float] = Field(
        default_factory=dict,
        description="Secondary effects {parameter: multiplier}",
    )


# Acids: positive "ph" multipliers for these lower pH instead of raising it.
ACID_TYPES: frozenset[ChemicalType] = frozenset(
    {
        ChemicalType.MURIATIC_ACID_14_5,
        ChemicalType.MURIATIC_ACID_15_7,
        ChemicalType.MURIATIC_ACID_20,
        ChemicalType.MURIATIC_ACID_28_3,
        ChemicalType.MURIATIC_ACID_31_45,
        ChemicalType.MURIATIC_ACID_34_6,
        ChemicalType.DRY_ACID,
    }
)

# Muriatic acid (31.45%) needed to offset borate products, in fl oz per oz of product.
# Boric acid is not listed because it barely changes pH and needs no acid.
BORATE_ACID_FACTORS: dict[ChemicalType, float] = {
    ChemicalType.BORAX_BORATE: 0.4765,
    ChemicalType.SODIUM_TETRABORATE_PENTAHYDRATE: 0.624,
}


def _bleach_multiplier(percent: float) -> float:
    """Calculate the FC multiplier (ppm * gallons per fl oz) for liquid chlorine.

    Labels above 9% are assumed to be trade percent, below that weight percent.
    1 gallon of 12.5% liquid chlorine raises 10,000 gallons by about 12.5 ppm.
    """
    multiplier = 75.71 * percent + 0.746 * percent**2
    if percent > 9:
        multiplier *= 1.02 - 0.008 * percent
    return multiplier


# ppm of TA used per ppm of FC when chlorine is used up: HOCl becomes HCl, one acid
# equivalent (50.045 g CaCO3) for each Cl2 equivalent (70.906 g)
_ACID_PER_FC = 50.045 / 70.906

# ppm of salt left behind per ppm of FC from liquid chlorine
_BLEACH_SALT_RATIO = 1607 / 976.562


# Define all chemicals with their properties
CHEMICALS: dict[ChemicalType, Chemical] = {
    # Chlorine - Liquid
    ChemicalType.BLEACH_6: Chemical(
        chemical_type=ChemicalType.BLEACH_6,
        name="Bleach 6%",
        multiplier=_bleach_multiplier(6),
        unit="fl_oz",
        affects="free_chlorine",
        secondary_effects={"salt": _bleach_multiplier(6) * _BLEACH_SALT_RATIO},
    ),
    ChemicalType.BLEACH_8_25: Chemical(
        chemical_type=ChemicalType.BLEACH_8_25,
        name="Bleach 8.25%",
        multiplier=_bleach_multiplier(8.25),
        unit="fl_oz",
        affects="free_chlorine",
        secondary_effects={"salt": _bleach_multiplier(8.25) * _BLEACH_SALT_RATIO},
    ),
    ChemicalType.BLEACH_10: Chemical(
        chemical_type=ChemicalType.BLEACH_10,
        name="Bleach 10%",
        multiplier=_bleach_multiplier(10),
        unit="fl_oz",
        affects="free_chlorine",
        secondary_effects={"salt": _bleach_multiplier(10) * _BLEACH_SALT_RATIO},
    ),
    ChemicalType.BLEACH_12_5: Chemical(
        chemical_type=ChemicalType.BLEACH_12_5,
        name="Bleach 12.5%",
        multiplier=_bleach_multiplier(12.5),
        unit="fl_oz",
        affects="free_chlorine",
        secondary_effects={"salt": _bleach_multiplier(12.5) * _BLEACH_SALT_RATIO},
    ),
    # Chlorine - Solid
    ChemicalType.TRICHLOR: Chemical(
        chemical_type=ChemicalType.TRICHLOR,
        name="Trichlor (90%)",
        multiplier=6854.95,
        unit="oz",
        affects="free_chlorine",
        secondary_effects={
            "cyanuric_acid": 4159.41,
            "total_alkalinity": -6854.95 * _ACID_PER_FC,
            "ph": -367.0,  # Lowers pH
            "salt": 5600.0,
        },
    ),
    ChemicalType.DICHLOR: Chemical(
        chemical_type=ChemicalType.DICHLOR,
        name="Dichlor (56%)",
        multiplier=4149.03,
        unit="oz",
        volume_factor=0.9351,
        affects="free_chlorine",
        secondary_effects={
            "cyanuric_acid": 3776.46,
            # Two chlorines form acid, and the sodium cyanurate offsets one of them
            "total_alkalinity": -4149.03 * _ACID_PER_FC / 2,
            "ph": -158.0,  # Lowers pH
            "salt": 3384.0,
        },
    ),
    ChemicalType.CAL_HYPO_48: Chemical(
        chemical_type=ChemicalType.CAL_HYPO_48,
        name="Cal-Hypo 48%",
        multiplier=3565.44,
        unit="oz",
        volume_factor=0.9352,
        affects="free_chlorine",
        secondary_effects={
            "calcium_hardness": 3827.09 * 48 / 73,
            "salt": 5500.0 * 48 / 73,
        },
    ),
    ChemicalType.CAL_HYPO_53: Chemical(
        chemical_type=ChemicalType.CAL_HYPO_53,
        name="Cal-Hypo 53%",
        multiplier=3936.84,
        unit="oz",
        volume_factor=0.9352,
        affects="free_chlorine",
        secondary_effects={
            "calcium_hardness": 3827.09 * 53 / 73,
            "salt": 5500.0 * 53 / 73,
        },
    ),
    ChemicalType.CAL_HYPO_65: Chemical(
        chemical_type=ChemicalType.CAL_HYPO_65,
        name="Cal-Hypo 65%",
        multiplier=4828.12,
        unit="oz",
        volume_factor=0.9352,
        affects="free_chlorine",
        secondary_effects={
            "calcium_hardness": 3827.09 * 65 / 73,
            "salt": 5500.0 * 65 / 73,
        },
    ),
    ChemicalType.CAL_HYPO_73: Chemical(
        chemical_type=ChemicalType.CAL_HYPO_73,
        name="Cal-Hypo 73%",
        multiplier=5422.41,
        unit="oz",
        volume_factor=0.9352,
        affects="free_chlorine",
        secondary_effects={
            "calcium_hardness": 3827.09,
            "salt": 5500.0,
        },
    ),
    ChemicalType.LITHIUM_HYPO: Chemical(
        chemical_type=ChemicalType.LITHIUM_HYPO,
        name="Lithium Hypochlorite (35%)",
        multiplier=2637.5,
        unit="oz",
        volume_factor=0.978,
        affects="free_chlorine",
        secondary_effects={
            "salt": 4170.0,
        },
    ),
    ChemicalType.CHLORINE_GAS: Chemical(
        chemical_type=ChemicalType.CHLORINE_GAS,
        name="Chlorine Gas",
        multiplier=7489.4,
        unit="oz",
        affects="free_chlorine",
        secondary_effects={
            "ph": -625.0,  # Lowers pH significantly
            # One acid when Cl2 dissolves and one when the HOCl is used up
            "total_alkalinity": -7489.4 * _ACID_PER_FC * 2,
            "salt": 6140.0,
        },
    ),
    # pH - Lowering (Acids)  # noqa: ERA001
    ChemicalType.MURIATIC_ACID_14_5: Chemical(
        chemical_type=ChemicalType.MURIATIC_ACID_14_5,
        name="Muriatic Acid 14.5% (10° Baumé)",
        multiplier=240.15 / 2.16897,  # Base multiplier / concentration factor
        unit="fl_oz",
        affects="ph",
        secondary_effects={"total_alkalinity": -3911.47 / 2.16897},
    ),
    ChemicalType.MURIATIC_ACID_15_7: Chemical(
        chemical_type=ChemicalType.MURIATIC_ACID_15_7,
        name="Muriatic Acid 15.7%",
        multiplier=240.15 / 2.0,
        unit="fl_oz",
        affects="ph",
        secondary_effects={"total_alkalinity": -3911.47 / 2.0},
    ),
    ChemicalType.MURIATIC_ACID_20: Chemical(
        chemical_type=ChemicalType.MURIATIC_ACID_20,
        name="Muriatic Acid 20%",
        multiplier=240.15 / 1.5725,
        unit="fl_oz",
        affects="ph",
        secondary_effects={"total_alkalinity": -3911.47 / 1.5725},
    ),
    ChemicalType.MURIATIC_ACID_28_3: Chemical(
        chemical_type=ChemicalType.MURIATIC_ACID_28_3,
        name="Muriatic Acid 28.3%",
        multiplier=240.15 / 1.11111,
        unit="fl_oz",
        affects="ph",
        secondary_effects={"total_alkalinity": -3911.47 / 1.11111},
    ),
    ChemicalType.MURIATIC_ACID_31_45: Chemical(
        chemical_type=ChemicalType.MURIATIC_ACID_31_45,
        name="Muriatic Acid 31.45% (20° Baumé)",
        multiplier=240.15,  # Reference concentration
        unit="fl_oz",
        affects="ph",
        secondary_effects={"total_alkalinity": -3911.47},
    ),
    ChemicalType.MURIATIC_ACID_34_6: Chemical(
        chemical_type=ChemicalType.MURIATIC_ACID_34_6,
        name="Muriatic Acid 34.6% (22° Baumé)",
        multiplier=240.15 / 0.909091,
        unit="fl_oz",
        affects="ph",
        secondary_effects={"total_alkalinity": -3911.47 / 0.909091},
    ),
    ChemicalType.DRY_ACID: Chemical(
        chemical_type=ChemicalType.DRY_ACID,
        name="Dry Acid (Sodium Bisulfate)",
        multiplier=178.66,
        unit="oz",
        volume_factor=0.6657,
        affects="ph",
        secondary_effects={"total_alkalinity": -2909.47},
    ),
    # pH - Raising
    ChemicalType.SODA_ASH: Chemical(
        chemical_type=ChemicalType.SODA_ASH,
        name="Soda Ash (Sodium Carbonate)",
        multiplier=218.68,
        unit="oz",
        volume_factor=0.8715,
        affects="ph",
        secondary_effects={"total_alkalinity": 7072.46},
    ),
    ChemicalType.BORAX: Chemical(
        chemical_type=ChemicalType.BORAX,
        name="Borax (20 Mule Team)",
        multiplier=110.05,
        unit="oz",
        volume_factor=0.9586,
        affects="ph",
        secondary_effects={"borates": 849.271, "total_alkalinity": 1949.93},
    ),
    # Alkalinity
    ChemicalType.BAKING_SODA: Chemical(
        chemical_type=ChemicalType.BAKING_SODA,
        name="Baking Soda (Sodium Bicarbonate)",
        multiplier=4259.15,
        unit="oz",
        volume_factor=0.7988,
        affects="total_alkalinity",
        secondary_effects={"ph": 9.091},  # Slight pH increase
    ),
    # Calcium
    ChemicalType.CALCIUM_CHLORIDE_ANHYDROUS: Chemical(
        chemical_type=ChemicalType.CALCIUM_CHLORIDE_ANHYDROUS,
        name="Calcium Chloride Anhydrous (94-97%)",
        multiplier=6754.11,
        unit="oz",
        volume_factor=0.7988,
        affects="calcium_hardness",
    ),
    ChemicalType.CALCIUM_CHLORIDE_DIHYDRATE: Chemical(
        chemical_type=ChemicalType.CALCIUM_CHLORIDE_DIHYDRATE,
        name="Calcium Chloride Dihydrate/Flake (77-80%)",
        multiplier=5098.82,
        unit="oz",
        volume_factor=1.148,
        affects="calcium_hardness",
    ),
    # Stabilizer (CYA)  # noqa: ERA001
    ChemicalType.CYA_GRANULAR: Chemical(
        chemical_type=ChemicalType.CYA_GRANULAR,
        name="Cyanuric Acid Granular",
        multiplier=7489.51,
        unit="oz",
        volume_factor=1.042,
        affects="cyanuric_acid",
        secondary_effects={"ph": -138.8},  # Slight pH decrease
    ),
    ChemicalType.CYA_LIQUID: Chemical(
        chemical_type=ChemicalType.CYA_LIQUID,
        name="Cyanuric Acid Liquid",
        multiplier=2890.0,
        unit="fl_oz",
        affects="cyanuric_acid",
        # Sold as monosodium cyanurate, so it adds one unit of alkalinity per CYA
        secondary_effects={"total_alkalinity": 2890.0 * CYA_COEFFICIENT},
    ),
    # Salt
    ChemicalType.POOL_SALT: Chemical(
        chemical_type=ChemicalType.POOL_SALT,
        name="Pool Salt (Sodium Chloride)",
        multiplier=7468.64,
        unit="oz",
        affects="salt",
    ),
    # Borates
    ChemicalType.BORAX_BORATE: Chemical(
        chemical_type=ChemicalType.BORAX_BORATE,
        name="Borax (for borate level)",
        multiplier=849.271,
        unit="oz",
        volume_factor=0.9586,
        affects="borates",
        secondary_effects={"ph": 110.05, "total_alkalinity": 1949.93},  # Raises pH
    ),
    ChemicalType.BORIC_ACID: Chemical(
        chemical_type=ChemicalType.BORIC_ACID,
        name="Boric Acid",
        multiplier=1309.52,
        unit="oz",
        volume_factor=1.075,
        affects="borates",
        secondary_effects={"ph": -7.559},  # Slight pH decrease
    ),
    ChemicalType.SODIUM_TETRABORATE_PENTAHYDRATE: Chemical(
        chemical_type=ChemicalType.SODIUM_TETRABORATE_PENTAHYDRATE,
        name="Sodium Tetraborate Pentahydrate (ProTeam Supreme)",
        multiplier=1111.69,
        unit="oz",
        affects="borates",
        secondary_effects={"ph": 166.8, "total_alkalinity": 2548.89},  # Raises pH
    ),
}


def get_chemical(chemical_type: ChemicalType) -> Chemical:
    """Get a chemical definition by type.

    Args:
        chemical_type: The type of chemical to retrieve.

    Returns:
        Chemical definition.

    Raises:
        ChemicalNotFoundError: If chemical type is not found.
    """
    if chemical_type not in CHEMICALS:
        raise ChemicalNotFoundError(f"Chemical type not found: {chemical_type}")
    return CHEMICALS[chemical_type]
