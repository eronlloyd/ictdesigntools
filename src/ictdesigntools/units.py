"""Units: the library works in metric (mm, mm², m, kg/m, N); imperial is a translation layer.

Measured values are soft conversions with exact factors, rounded only for display.
Designations (trade sizes, bar sizes) are hard conversions, looked up in each module's tables.
"""

MM_PER_IN = 25.4
M_PER_FT = 0.3048
KG_PER_LB = 0.45359237
STANDARD_GRAVITY = 9.80665  # m/s²
N_PER_LBF = KG_PER_LB * STANDARD_GRAVITY  # 4.4482216152605
KG_PER_M_PER_LB_PER_FT = KG_PER_LB / M_PER_FT
M3_PER_YD3 = (3 * M_PER_FT) ** 3
L_PER_US_GAL = 3.785411784


def in_to_mm(value: float) -> float:
    """Inches to millimetres."""
    return value * MM_PER_IN


def mm_to_in(value: float) -> float:
    """Millimetres to inches."""
    return value / MM_PER_IN


def in2_to_mm2(value: float) -> float:
    """Square inches to square millimetres."""
    return value * MM_PER_IN**2


def mm2_to_in2(value: float) -> float:
    """Square millimetres to square inches."""
    return value / MM_PER_IN**2


def ft_to_m(value: float) -> float:
    """Feet to metres."""
    return value * M_PER_FT


def m_to_ft(value: float) -> float:
    """Metres to feet."""
    return value / M_PER_FT


def lb_per_ft_to_kg_per_m(value: float) -> float:
    """Pounds per foot to kilograms per metre."""
    return value * KG_PER_M_PER_LB_PER_FT


def kg_per_m_to_lb_per_ft(value: float) -> float:
    """Kilograms per metre to pounds per foot."""
    return value / KG_PER_M_PER_LB_PER_FT


def lbf_to_n(value: float) -> float:
    """Pounds-force to newtons."""
    return value * N_PER_LBF


def n_to_lbf(value: float) -> float:
    """Newtons to pounds-force."""
    return value / N_PER_LBF


def kg_to_lb(value: float) -> float:
    """Kilograms to pounds."""
    return value / KG_PER_LB


def lb_to_kg(value: float) -> float:
    """Pounds to kilograms."""
    return value * KG_PER_LB


def m3_to_yd3(value: float) -> float:
    """Cubic metres to cubic yards."""
    return value / M3_PER_YD3


def l_to_us_gal(value: float) -> float:
    """Litres to US gallons."""
    return value / L_PER_US_GAL
