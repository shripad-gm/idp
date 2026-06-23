"""
speed_profile.py — Trapezoidal speed profile for maglev energy model
Indian Maglev IDP Project

Fills the biggest gap in the physics engine:
  - Acceleration zones: 0 → cruise speed
  - Cruise zones: constant speed
  - Deceleration zones: cruise → 0 at station
  - Station dwell: hotel + platform power while stopped
  - Wind effect: headwind/tailwind changes effective drag speed
  - Passenger load: occupancy % modifies train mass
"""

import math
from physics_engine import physics_constants as pc

# ─────────────────────────────────────────────────────────────
# OPERATIONAL CONSTANTS
# ─────────────────────────────────────────────────────────────
MAX_ACCEL       = 0.10      # m/s²  — SCMaglev typical service acceleration
MAX_DECEL       = 0.12      # m/s²  — slightly harder braking allowed
DWELL_TIME      = 180       # s     — station stop time (3 minutes)
PLATFORM_POWER  = 200_000   # W     — platform HVAC + lighting + signalling
PASSENGER_MASS  = 70        # kg    — average passenger + luggage
SEATS_PER_CAR   = 68        # seats — SCMaglev L0 per-car capacity


# ─────────────────────────────────────────────────────────────
# 1. SPEED PROFILE BUILDER
# ─────────────────────────────────────────────────────────────

def build_speed_profile(
    total_distance_m: float,
    cruise_speed_mps: float,
    n_intermediate_stops: int = 0,
    wind_speed_mps: float = 0.0,      # positive = headwind, negative = tailwind
    occupancy_fraction: float = 0.7,  # 0.0 = empty, 1.0 = full
) -> list:
    """
    Build a trapezoidal speed profile for a complete journey.

    Divides the route into:
      [accel] [cruise] [decel] [dwell] × (n_stops + 1 leg)

    Each "zone" becomes a mini-segment with:
      - distance, elevation-equivalent (0 for profile calc)
      - effective speed (for drag calculation)
      - is_accel / is_decel / is_dwell flags
      - effective mass (adjusted for passenger load)
      - effective relative speed (adjusted for wind)

    Args:
        total_distance_m:     total route length in metres
        cruise_speed_mps:     target cruise speed in m/s
        n_intermediate_stops: number of stops between origin and dest
        wind_speed_mps:       headwind speed (positive = against motion)
        occupancy_fraction:   fraction of seats filled (0–1)

    Returns:
        list of zone dicts for compute_profile_energy()
    """
    # Effective train mass with passengers
    total_seats = SEATS_PER_CAR * pc.n_cars
    passenger_mass = total_seats * occupancy_fraction * PASSENGER_MASS
    effective_mass = pc.m + passenger_mass

    # Acceleration/deceleration distances
    d_accel = 0.5 * cruise_speed_mps**2 / MAX_ACCEL
    d_decel = 0.5 * cruise_speed_mps**2 / MAX_DECEL
    d_transition = d_accel + d_decel    # per stop (decel into + accel out of)

    n_legs = n_intermediate_stops + 1   # number of running legs
    total_transition = d_transition * n_intermediate_stops + d_accel + d_decel

    if total_transition > total_distance_m:
        # Route too short — train never reaches cruise speed
        # Just do a triangular profile (accel to midpoint, decel to end)
        return _triangular_profile(total_distance_m, effective_mass, wind_speed_mps)

    cruise_distance_total = total_distance_m - total_transition
    cruise_per_leg = cruise_distance_total / n_legs

    zones = []

    for leg in range(n_legs):
        is_first_leg = (leg == 0)
        is_last_leg  = (leg == n_legs - 1)

        # Acceleration phase (from stop or from start)
        zones.append({
            "type"        : "accel",
            "d"           : d_accel,
            "v_start"     : 0.0,
            "v_end"       : cruise_speed_mps,
            "v_avg"       : cruise_speed_mps / 2,
            "mass"        : effective_mass,
            "wind"        : wind_speed_mps,
        })

        # Cruise phase
        zones.append({
            "type"        : "cruise",
            "d"           : cruise_per_leg,
            "v_start"     : cruise_speed_mps,
            "v_end"       : cruise_speed_mps,
            "v_avg"       : cruise_speed_mps,
            "mass"        : effective_mass,
            "wind"        : wind_speed_mps,
        })

        # Deceleration phase
        zones.append({
            "type"        : "decel",
            "d"           : d_decel,
            "v_start"     : cruise_speed_mps,
            "v_end"       : 0.0,
            "v_avg"       : cruise_speed_mps / 2,
            "mass"        : effective_mass,
            "wind"        : wind_speed_mps,
        })

        # Station dwell (not on last leg's destination — already stopped)
        if not is_last_leg:
            zones.append({
                "type"        : "dwell",
                "d"           : 0.0,
                "duration_s"  : DWELL_TIME,
                "mass"        : effective_mass,
                "wind"        : 0.0,
            })

    return zones


def _triangular_profile(total_distance_m: float, mass: float,
                         wind_speed_mps: float) -> list:
    """Fallback for very short routes: accel to midpoint, decel to end."""
    d_half = total_distance_m / 2
    v_peak = math.sqrt(2 * MAX_ACCEL * d_half)
    return [
        {"type": "accel", "d": d_half, "v_start": 0, "v_end": v_peak,
         "v_avg": v_peak/2, "mass": mass, "wind": wind_speed_mps},
        {"type": "decel", "d": d_half, "v_start": v_peak, "v_end": 0,
         "v_avg": v_peak/2, "mass": mass, "wind": wind_speed_mps},
    ]


# ─────────────────────────────────────────────────────────────
# 2. ZONE ENERGY CALCULATOR
# ─────────────────────────────────────────────────────────────

def compute_zone_energy(zone: dict, rho: float) -> dict:
    """
    Compute energy for one speed-profile zone.

    Accel/decel zones use average speed for drag and add/recover KE.
    Cruise zones use full cruise speed.
    Dwell zones use fixed platform + hotel power × dwell time.

    Wind effect: drag is computed on relative speed v_rel = v + v_wind.
    Negative wind (tailwind) reduces drag.

    Returns:
        dict with energy breakdown in Joules
    """
    zone_type = zone["type"]
    mass      = zone["mass"]
    wind      = zone.get("wind", 0.0)

    if zone_type == "dwell":
        dt = zone["duration_s"]
        P_hotel   = pc.BASE_POWER_PER_CAR * pc.n_cars + pc.CRYO_POWER
        E_dwell   = (P_hotel + PLATFORM_POWER) * dt
        return {"total": E_dwell, "ke": 0, "drag": 0,
                "eddy": 0, "base": E_dwell, "regen": 0, "type": "dwell"}

    d     = zone["d"]
    v_avg = zone["v_avg"]
    v_end = zone["v_end"]
    v_sta = zone["v_start"]

    if d <= 0 or v_avg <= 0:
        return {"total": 0, "ke": 0, "drag": 0,
                "eddy": 0, "base": 0, "regen": 0, "type": zone_type}

    t = d / v_avg   # time in zone

    # Effective relative speed for aerodynamic drag
    v_rel = max(v_avg + wind, 0.0)

    # Aerodynamic drag energy
    F_aero = 0.5 * rho * pc.Cd * pc.A * v_rel**2
    E_aero = (F_aero * d) / pc.eta

    # Eddy current drag energy (on actual speed, not wind-relative)
    F_eddy = pc.k_eddy * mass * v_avg**2
    E_eddy = (F_eddy * d) / pc.eta

    # Hotel + cryo
    P_hotel = pc.BASE_POWER_PER_CAR * pc.n_cars + pc.CRYO_POWER
    E_base  = P_hotel * t

    # Kinetic energy change
    delta_ke = 0.5 * mass * (v_end**2 - v_sta**2)

    if zone_type == "accel":
        E_ke    = delta_ke / pc.eta   # grid pays more than ΔKE due to losses
        E_regen = 0.0
    elif zone_type == "decel":
        E_ke    = 0.0
        E_regen = pc.regen_eff * abs(delta_ke)   # recover fraction back to grid
    else:  # cruise
        E_ke    = 0.0
        E_regen = 0.0

    E_total = E_aero + E_eddy + E_base + E_ke - E_regen
    return {
        "total" : max(E_total, 0.0),
        "ke"    : E_ke,
        "drag"  : E_aero,
        "eddy"  : E_eddy,
        "base"  : E_base,
        "regen" : E_regen,
        "type"  : zone_type,
    }


# ─────────────────────────────────────────────────────────────
# 3. FULL PROFILE ENERGY
# ─────────────────────────────────────────────────────────────

def compute_profile_energy(
    total_distance_m: float,
    cruise_speed_mps: float,
    rho: float = 1.10,
    n_intermediate_stops: int = 0,
    wind_speed_mps: float = 0.0,
    occupancy_fraction: float = 0.7,
    grade_energy_J: float = 0.0,       # pass in from segment model
    regen_grade_J: float = 0.0,        # pass in from segment model
) -> dict:
    """
    Compute total journey energy including speed profile.

    This is the TOP-LEVEL function that combines:
      1. Speed profile (accel/cruise/decel/dwell) from this module
      2. Grade + tunnel + curve energy from segment_model.py segment model

    Args:
        total_distance_m:     total route distance (m)
        cruise_speed_mps:     cruise speed (m/s)
        rho:                  air density (kg/m³), use route average
        n_intermediate_stops: stops between O and D
        wind_speed_mps:       headwind (+) or tailwind (-) in m/s
        occupancy_fraction:   seat fill fraction 0–1
        grade_energy_J:       gradient energy from segment model (signed)
        regen_grade_J:        slope regen from segment model (J, positive)

    Returns:
        dict with total_J, total_kWh, breakdown, kWh_per_km
    """
    zones = build_speed_profile(
        total_distance_m, cruise_speed_mps,
        n_intermediate_stops, wind_speed_mps, occupancy_fraction
    )

    totals = {"ke": 0, "drag": 0, "eddy": 0, "base": 0, "regen": 0}
    for zone in zones:
        z = compute_zone_energy(zone, rho)
        for k in totals:
            totals[k] += z[k]

    # Add grade contributions from segment model
    grade_net = grade_energy_J  # already signed (negative = downhill help)
    totals["regen"] += regen_grade_J

    total_J   = sum(totals[k] for k in ["ke","drag","eddy","base"]) + grade_net - regen_grade_J
    total_J   = max(total_J, 0.0)
    total_kWh = total_J / 3_600_000

    return {
        "total_J"      : total_J,
        "total_kWh"    : total_kWh,
        "kWh_per_km"   : total_kWh / (total_distance_m / 1000) if total_distance_m > 0 else 0,
        "breakdown"    : {
            "acceleration_ke" : totals["ke"]   / 3_600_000,
            "aero_drag"       : totals["drag"] / 3_600_000,
            "eddy_drag"       : totals["eddy"] / 3_600_000,
            "hotel_base"      : totals["base"] / 3_600_000,
            "grade"           : grade_net      / 3_600_000,
            "regen_total"     : totals["regen"]/ 3_600_000,
        },
        "zones"        : len(zones),
        "n_stops"      : n_intermediate_stops,
        "wind_mps"     : wind_speed_mps,
        "occupancy"    : occupancy_fraction,
    }


# ─────────────────────────────────────────────────────────────
# SELF TEST
# ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    from segment_model import air_density

    print("Speed Profile Self-Test")
    print("="*50)

    routes = [
        ("Bangalore→Chennai", 390_000, 3, 500),
        ("Delhi→Mumbai",     1_400_000, 3, 3),
        ("Delhi→Kolkata",    1_500_000, 4, 2),
    ]

    for name, dist, stops, wind in routes:
        v = 500/3.6
        rho = air_density(35, 400)
        result = compute_profile_energy(
            total_distance_m=dist,
            cruise_speed_mps=v,
            rho=rho,
            n_intermediate_stops=stops,
            wind_speed_mps=wind,
            occupancy_fraction=0.7,
        )
        print(f"\n{name}  ({dist/1000:.0f} km, {stops} stops, wind {wind} m/s)")
        print(f"  Total energy : {result['total_kWh']:,.0f} kWh")
        print(f"  Energy/km    : {result['kWh_per_km']:.1f} kWh/km")
        b = result['breakdown']
        print(f"  Accel KE     : {b['acceleration_ke']:.0f} kWh")
        print(f"  Aero drag    : {b['aero_drag']:.0f} kWh")
        print(f"  Eddy drag    : {b['eddy_drag']:.0f} kWh")
        print(f"  Hotel/base   : {b['hotel_base']:.0f} kWh")
        print(f"  Regen        : {b['regen_total']:.0f} kWh")
    print("="*50)
