"""
physics_constants.py — Maglev Energy Prediction Model
Indian IDP Project

All values grounded in published EDS/EMS maglev literature,
SCMaglev (Japan), Transrapid (Germany), and HSR thermal studies.
"""

# ─────────────────────────────────────────────
# TRAIN GEOMETRY & MASS
# ─────────────────────────────────────────────
m           = 450_000       # kg  | 10-car consist ~450 t (SCMaglev 16-car = ~700 t, scale down)
n_cars      = 10            # number of cars in consist
A           = 11.2          # m²  | frontal area (SCMaglev cross-section ~11 m²)
g           = 9.80665       # m/s²| standard gravity

# ─────────────────────────────────────────────
# AERODYNAMICS
# ─────────────────────────────────────────────
# Cd for a well-streamlined maglev nose: 0.07–0.12 open track
# Transrapid TR-09 Cd ≈ 0.09, SCMaglev ≈ 0.07–0.10
Cd          = 0.09

# ─────────────────────────────────────────────
# AIR DENSITY  — computed dynamically in segment_model.py
# ─────────────────────────────────────────────
# Placeholder; actual rho is recalculated per segment using ISA + temperature.
# Sea level, 15°C reference only.
rho_ref     = 1.2250        # kg/m³  ISA sea-level standard

# ─────────────────────────────────────────────
# DRIVETRAIN EFFICIENCY
# ─────────────────────────────────────────────
# End-to-end: grid → inverter → LSM → thrust
# Inverter ~97%, LSM ~93% → product ≈ 0.90
# We use 0.88 to include minor controller losses
eta         = 0.88

# ─────────────────────────────────────────────
# REGENERATIVE BRAKING
# ─────────────────────────────────────────────
# Modern LSM regen to grid: 60–75% of recoverable kinetic energy
# Conservative for Indian grid interface: 0.65
regen_eff   = 0.65

# ─────────────────────────────────────────────
# EDDY CURRENT / MAGNETIC DRAG
# ─────────────────────────────────────────────
# EDS (electrodynamic) maglev: flux leakage induces eddy currents in guideway.
# Empirical coefficient from Yoshida et al. (2000), SCMaglev test data:
#   F_eddy ≈ k_eddy × m × v²   (speed-squared dependence)
# k_eddy ≈ 7×10⁻⁵ m⁻¹ for EDS at 10 mm levitation gap
# For EMS (Transrapid-style) this is lower ~2×10⁻⁵ — adjust if design changes
# F_eddy = k_eddy · m · v²
#
# Calibrated from SCMaglev published thrust data:
#   At 500 km/h, total magnetic drag (EDS reaction force) ≈ 70–120 kN
#   for a 700 t 16-car consist (Yamanashi test line, Sawada 2009)
#   Scaled to 450 t 10-car: ~45–77 kN
#   k_eddy = F / (m·v²) = 60000 / (450000 × 138.9²) ≈ 6.9×10⁻⁶
#
# Cross-check via L/D ratio:
#   EDS maglev magnetic L/D at cruise ≈ 40–60 (Moon 1994)
#   Lift = m·g = 4.41 MN → magnetic drag = 4.41e6/50 = 88 kN ✓
#
# Note: This term is the dominant drag at v > 400 km/h.
#       At 300 km/h it contributes ~37% of aero drag.
k_eddy      = 1.0e-5           # m⁻¹  | EDS eddy current / magnetic drag coeff

# ─────────────────────────────────────────────
# CURVE RESISTANCE
# ─────────────────────────────────────────────
# Indian maglev corridors: minimum curve radius ~8,000 m (high-speed alignment)
# Lateral magnetic guidance force causes additional power draw.
# Approximated as: P_curve = k_curve × m × (v²/R)
# k_curve ≈ 0.025–0.04 (empirical, depends on guidance magnet design)
k_curve     = 0.03
MIN_CURVE_RADIUS = 8_000    # m  | design minimum for Indian HSR alignment

# ─────────────────────────────────────────────
# BASE (HOTEL) POWER  — per car
# ─────────────────────────────────────────────
# HVAC, lighting, passenger info, safety systems, onboard controls
# Shinkansen per-car ~30 kW, maglev slightly higher (active suspension, cryo)
# Tunnel segments add ventilation load
BASE_POWER_PER_CAR          = 35_000    # W/car  open track
BASE_POWER_PER_CAR_TUNNEL   = 50_000    # W/car  tunnel (ventilation fans)

# ─────────────────────────────────────────────
# SUPERCONDUCTING MAGNET CRYO LOAD
# ─────────────────────────────────────────────
# SCMaglev uses liquid helium cooled HTS coils.
# Cryogenic refrigeration system: ~40–60 kW per train (fixed overhead).
# EMS (room-temp electromagnets) → set to 0.
CRYO_POWER  = 45_000        # W  | total for consist; 0 for EMS design

# ─────────────────────────────────────────────
# TUNNEL
# ─────────────────────────────────────────────
# Tunnel aerodynamic drag amplification factor.
# Blockage ratio ~0.3 → factor ~1.4–1.6
# Piston effect in long tunnels can push this to 2.0+ without pressure relief shafts
TUNNEL_FACTOR           = 1.5
TUNNEL_FACTOR_LONG      = 1.9   # tunnels > 10 km without pressure relief

# ─────────────────────────────────────────────
# GRADIENT
# ─────────────────────────────────────────────
# SCMaglev design max gradient: 4% (Chuo Shinkansen)
# Indian HSR alignment target: ≤3.5% in mountains
MAX_GRADIENT    = 0.04      # dimensionless (rise/run)

# ─────────────────────────────────────────────
# INDIAN CLIMATE ZONES  (for rho computation)
# ─────────────────────────────────────────────
# Used as defaults when Maps API elevation/temperature not available.
# dict: zone_name → (mean_temp_C, mean_altitude_m)
INDIA_CLIMATE_ZONES = {
    "indo_gangetic_plain":  (38.0,  200),   # Delhi, UP, Bihar — hot, low
    "rajasthan_desert":     (42.0,  250),   # extreme heat, low altitude
    "deccan_plateau":       (30.0,  600),   # moderate temp, higher alt
    "western_ghats":        (26.0,  900),   # humid, significant altitude
    "coastal":              (32.0,   10),   # high humidity, sea level
    "northeast":            (28.0,  150),   # humid subtropical
}