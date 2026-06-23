"""
segment_model.py — Maglev Energy Demand Physics Engine
Indian IDP Project

Physics model hierarchy:
  1. Aerodynamic drag              F_aero  = ½ρCdAv²
  2. Gradient (gravitational) force F_grade = mg·sin(θ) ≈ mg·(dh/d)
  3. Eddy current / magnetic drag  F_eddy  = k_eddy·m·v²
  4. Curve resistance              P_curve = k_curve·m·(v²/R)
  5. Acceleration energy           ΔKE / η  (or regen recovery)
  6. Base hotel power              per car, tunnel-adjusted
  7. Cryo system power             fixed overhead (EDS designs)
  8. Regenerative braking          slope + kinetic, non-overlapping
"""

import math

# ── Portable import: works as standalone script AND as package module ──────────
# Running directly:   python physics_engine/segment_model.py  → sys.path has physics_engine/
#                     so `import physics_constants` works.
# Imported by API:    from physics_engine.segment_model import ... → package import, so
#                     `from physics_engine import physics_constants` works.
try:
    # Package context: imported as physics_engine.segment_model
    from physics_engine import physics_constants as pc
except ImportError:
    # Standalone context: run directly from inside physics_engine/
    import physics_constants as pc


# ─────────────────────────────────────────────────────────────
# AIR DENSITY  (ISA with temperature lapse)
# ─────────────────────────────────────────────────────────────

def air_density(temp_c: float, altitude_m: float) -> float:
    """
    Compute air density using the barometric pressure formula + ideal gas law.

    p(h) = p₀ · exp( -g · M · h / (R · T) )
    ρ = p / (R_specific · T)

    Args:
        temp_c:     actual air temperature at segment (°C)
        altitude_m: mean altitude of segment above MSL (m)

    Returns:
        air density in kg/m³
    """
    p0     = 101_325.0
    g      = 9.80665
    M      = 0.028_964
    R      = 8.314_47
    R_spec = 287.05

    T = max(temp_c + 273.15, 180.0)
    p = p0 * math.exp(-g * M * altitude_m / (R * T))
    return p / (R_spec * T)


# ─────────────────────────────────────────────────────────────
# DRAG FORCE
# ─────────────────────────────────────────────────────────────

def compute_drag(v: float, rho: float, is_tunnel: bool = False,
                 tunnel_length_m: float = 0) -> float:
    """Aerodynamic drag: F_aero = ½ρCdAv²  with tunnel correction."""
    factor = 1.0
    if is_tunnel:
        factor = (pc.TUNNEL_FACTOR_LONG
                  if tunnel_length_m >= 10_000
                  else pc.TUNNEL_FACTOR)
    return 0.5 * rho * pc.Cd * pc.A * v**2 * factor


# ─────────────────────────────────────────────────────────────
# GRADIENT FORCE
# ─────────────────────────────────────────────────────────────

def compute_gradient_force(dh: float, d: float) -> float:
    """F_grade = m·g·sin(θ) ≈ m·g·(dh/d).  Positive = uphill (resistive)."""
    if d < 1e-3:
        return 0.0
    slope = dh / d
    slope = max(min(slope, pc.MAX_GRADIENT), -pc.MAX_GRADIENT)
    return pc.m * pc.g * slope


# ─────────────────────────────────────────────────────────────
# EDDY CURRENT / MAGNETIC DRAG
# ─────────────────────────────────────────────────────────────

def compute_eddy_drag(v: float) -> float:
    """F_eddy = k_eddy · m · v²"""
    return pc.k_eddy * pc.m * v**2


# ─────────────────────────────────────────────────────────────
# CURVE RESISTANCE
# ─────────────────────────────────────────────────────────────

def compute_curve_power(v: float, curve_radius_m: float = None) -> float:
    """P_curve = k_curve · m · (v²/R)"""
    R = curve_radius_m if curve_radius_m else pc.MIN_CURVE_RADIUS
    if R <= 0:
        return 0.0
    return pc.k_curve * pc.m * (v**2 / R)


# ─────────────────────────────────────────────────────────────
# ACCELERATION ENERGY
# ─────────────────────────────────────────────────────────────

def compute_acceleration_energy(v1: float, v2: float) -> float:
    """
    Acceleration:   E = ΔKE / η   (grid pays more than ΔKE)
    Deceleration:   E = regen_eff · ΔKE  (negative = recovery)
    """
    delta_ke = 0.5 * pc.m * (v2**2 - v1**2)
    if v2 > v1:
        return delta_ke / pc.eta
    else:
        return pc.regen_eff * delta_ke


# ─────────────────────────────────────────────────────────────
# SEGMENT ENERGY
# ─────────────────────────────────────────────────────────────

def compute_segment_energy(
    d: float,
    dh: float,
    v: float,
    is_tunnel: bool = False,
    temp_c: float = 35.0,
    altitude_m: float = 300.0,
    curve_radius_m: float = None,
    is_decelerating: bool = False,
) -> dict:
    """Compute energy consumed over a single route segment."""
    if d < 1e-3 or v <= 0:
        return {k: 0.0 for k in ['total','aero','eddy','grade','curve','base','regen']}

    t = d / v

    rho     = air_density(temp_c, altitude_m)
    F_aero  = compute_drag(v, rho, is_tunnel, tunnel_length_m=d)
    E_aero  = (F_aero * d) / pc.eta

    F_eddy  = compute_eddy_drag(v)
    E_eddy  = (F_eddy * d) / pc.eta

    F_grade = compute_gradient_force(dh, d)
    E_grade = (F_grade * d) / pc.eta   # negative if downhill

    P_curve = compute_curve_power(v, curve_radius_m)
    E_curve = P_curve * t

    p_per_car = (pc.BASE_POWER_PER_CAR_TUNNEL if is_tunnel
                 else pc.BASE_POWER_PER_CAR)
    E_base  = (p_per_car * pc.n_cars + pc.CRYO_POWER) * t

    # Slope regen (downhill only; kinetic regen handled in compute_acceleration_energy)
    E_regen = 0.0
    if dh < 0:
        E_regen = pc.regen_eff * pc.m * pc.g * abs(dh)

    E_total = max(E_aero + E_eddy + E_grade + E_curve + E_base - E_regen, 0.0)

    return {
        'total' : E_total,
        'aero'  : E_aero,
        'eddy'  : E_eddy,
        'grade' : E_grade,
        'curve' : E_curve,
        'base'  : E_base,
        'regen' : E_regen,
    }


# ─────────────────────────────────────────────────────────────
# TOTAL ENERGY
# ─────────────────────────────────────────────────────────────

def compute_total_energy(segments: list) -> dict:
    """Compute total energy for a complete route from a list of segment dicts."""
    totals = {
        'aero': 0.0, 'eddy': 0.0, 'grade': 0.0,
        'curve': 0.0, 'base': 0.0, 'regen': 0.0,
    }
    acc_total   = 0.0
    per_segment = []
    prev_v      = 0.0

    for i, seg in enumerate(segments):
        d   = seg['d']
        dh  = seg['dh']
        v   = seg['v']

        next_v          = segments[i + 1]['v'] if i + 1 < len(segments) else 0.0
        is_decelerating = (next_v < v)

        result = compute_segment_energy(
            d               = d,
            dh              = dh,
            v               = v,
            is_tunnel       = seg.get('tunnel', False),
            temp_c          = seg.get('temp_c', 35.0),
            altitude_m      = seg.get('altitude_m', 300.0),
            curve_radius_m  = seg.get('curve_radius_m', None),
            is_decelerating = is_decelerating,
        )

        # Skip kinetic regen when downhill+decelerating to avoid double-count with slope regen
        downhill_and_decelerating = (dh < 0 and is_decelerating)
        acc_energy = 0.0 if (downhill_and_decelerating and next_v < v) \
                     else compute_acceleration_energy(prev_v, v)
        acc_total += acc_energy

        for k in totals:
            totals[k] += result[k]

        per_segment.append({
            'segment'    : seg.get('name', f'Segment {i+1}'),
            'energy_J'   : result['total'] + acc_energy,
            'energy_kWh' : (result['total'] + acc_energy) / 3_600_000,
            'components' : result,
            'acc_energy_J': acc_energy,
        })

        prev_v = v

    total_J   = sum(r['energy_J'] for r in per_segment)
    total_kWh = total_J / 3_600_000

    return {
        'total_J'      : total_J,
        'total_kWh'    : total_kWh,
        'breakdown'    : totals,
        'per_segment'  : per_segment,
        'regen_total_J': totals['regen'],
        'acc_energy_J' : acc_total,
    }


# ─────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────

def segments_from_elevation_profile(
    distances_m, elevations_m, speeds_mps,
    temps_c=None, tunnel_flags=None, curve_radii=None,
):
    n_segs       = len(distances_m) - 1
    temps_c      = temps_c      or [35.0]  * n_segs
    tunnel_flags = tunnel_flags or [False] * n_segs
    curve_radii  = curve_radii  or [None]  * n_segs
    segments     = []
    for i in range(n_segs):
        d   = distances_m[i+1] - distances_m[i]
        dh  = elevations_m[i+1] - elevations_m[i]
        alt = (elevations_m[i] + elevations_m[i+1]) / 2.0
        segments.append({
            'd': max(d, 0.0), 'dh': dh, 'v': speeds_mps[i],
            'tunnel': tunnel_flags[i], 'temp_c': temps_c[i],
            'altitude_m': alt, 'curve_radius_m': curve_radii[i],
        })
    return segments


def energy_per_km(total_result: dict, total_distance_m: float) -> float:
    if total_distance_m <= 0:
        return 0.0
    return total_result['total_kWh'] / (total_distance_m / 1000.0)


# ─────────────────────────────────────────────────────────────
# SELF-TEST
# ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    DELHI_MUMBAI = [
        {"name": "Delhi plains",     "d": 300_000, "dh":   50, "v": 138.9, "temp_c": 40, "altitude_m": 220, "tunnel": False},
        {"name": "Rajasthan desert", "d": 350_000, "dh":  -30, "v": 138.9, "temp_c": 44, "altitude_m": 250, "tunnel": False},
        {"name": "Deccan ascent",    "d": 200_000, "dh":  550, "v": 111.1, "temp_c": 32, "altitude_m": 500, "tunnel": False},
        {"name": "W. Ghats tunnel",  "d":  80_000, "dh": -200, "v":  83.3, "temp_c": 24, "altitude_m": 700, "tunnel": True },
        {"name": "Konkan coast",     "d": 120_000, "dh": -200, "v": 138.9, "temp_c": 30, "altitude_m":  50, "tunnel": False},
        {"name": "Mumbai approach",  "d":  50_000, "dh":  -20, "v":  55.6, "temp_c": 31, "altitude_m":  10, "tunnel": False},
    ]

    result     = compute_total_energy(DELHI_MUMBAI)
    total_dist = sum(s['d'] for s in DELHI_MUMBAI)

    print("=" * 60)
    print("  DELHI → MUMBAI  |  Maglev Energy Estimate")
    print("=" * 60)
    print(f"  Total distance   : {total_dist/1000:.0f} km")
    print(f"  Total energy     : {result['total_kWh']:,.1f} kWh")
    print(f"  Specific energy  : {energy_per_km(result, total_dist):.1f} kWh/km")
    print(f"  Regen recovered  : {result['regen_total_J']/3_600_000:,.1f} kWh")
    print()
    print("  Component breakdown:")
    b = result['breakdown']
    total_j = result['total_J']
    for component, val in b.items():
        pct  = 100 * val / total_j if total_j > 0 else 0
        sign = "-" if component == 'regen' else " "
        print(f"    {sign}{component:<8} : {val/3_600_000:>8,.1f} kWh  ({pct:5.1f}%)")
    print()
    print("  Segment breakdown:")
    for s in result['per_segment']:
        print(f"    {s['segment']:<26} : {s['energy_kWh']:>8,.1f} kWh")
    print("=" * 60)
    print(f"  Benchmark: SCMaglev Yamanashi ≈ 41 kWh/km at 500 km/h")
    print(f"  Your model: {energy_per_km(result, total_dist):.1f} kWh/km")