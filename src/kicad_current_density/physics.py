"""Material constants and conversions (TraceHeat-compatible).

sigma0 = 5.8e7 S/m at 20 C (rho0 = 1.7241e-8 ohm*m, IACS annealed copper)
sigma(T) = sigma0 / (1 + alpha * (T - 20)),  alpha = 0.00393 1/C
1 oz/ft^2 copper ~= 35 um (editable)
"""
from __future__ import annotations

SIGMA0_S_PER_M = 5.8e7
ALPHA_PER_C = 0.00393
T_REF_C = 20.0
T_MIN_C, T_MAX_C = -50.0, 100.0
UM_PER_OZ = 35.0
DEFAULT_COPPER_UM = 35.0
DEFAULT_PLATING_UM = 25.0
J_CAUTION_A_MM2 = 15.0
J_DANGER_A_MM2 = 30.0


def sigma_at(temp_c: float, sigma0: float = SIGMA0_S_PER_M, alpha: float = ALPHA_PER_C) -> float:
    """Copper conductivity [S/m] at temperature temp_c [C] (linear model)."""
    if not (T_MIN_C - 1e-9 <= temp_c <= T_MAX_C + 1e-9):
        raise ValueError(f"temperature {temp_c} C outside supported range {T_MIN_C}..{T_MAX_C} C")
    denom = 1.0 + alpha * (temp_c - T_REF_C)
    return sigma0 / denom


def rho_at(temp_c: float, sigma0: float = SIGMA0_S_PER_M, alpha: float = ALPHA_PER_C) -> float:
    return 1.0 / sigma_at(temp_c, sigma0, alpha)


def oz_to_um(oz: float, um_per_oz: float = UM_PER_OZ) -> float:
    return oz * um_per_oz


def um_to_oz(um: float, um_per_oz: float = UM_PER_OZ) -> float:
    return um / um_per_oz


def sheet_resistance(rho_ohm_m: float, thickness_m: float) -> float:
    """R_s = rho / t  [ohm per square]."""
    return rho_ohm_m / thickness_m
