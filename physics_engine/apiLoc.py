"""
apiLoc.py — Real-world route → physics segments pipeline
Indian Maglev IDP Project

v2 fixes:
  - ELEVATION: ORS directions with elevation=True returns 3D geometry [lon,lat,elev]
    Eliminates open-elevation.com dependency entirely (was timing out)
  - ROUTING: Waypoints through realistic corridor cities instead of straight geodesic
    Follows existing highway/railway alignments (realistic for planning approvals)
  - RESILIENCE: retry logic with exponential backoff on API calls
  - DOWNSAMPLING: configurable point density to control segment count
"""

import math
import time
import numpy as np
import requests
from openrouteservice import convert
from scipy.signal import savgol_filter

# ─────────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────────
ORS_API_KEY      = "eyJvcmciOiI1YjNjZTM1OTc4NTExMTAwMDFjZjYyNDgiLCJpZCI6IjgwMTNjZTI1YTM2YjQ2OTM4NzE0YThjMzRiOWY0M2FiIiwiaCI6Im11cm11cjY0In0="
ORS_URL          = "https://api.openrouteservice.org/v2/directions/driving-car"

CRUISE_SPEED_KMH = 500
TARGET_SEG_LEN   = 400          # m — accumulated segment length
MIN_RAIL_RADIUS  = 8_000        # m — maglev minimum curve radius
DOWNSAMPLE_STEP  = 3            # take every Nth point (reduces API point count)
MAX_RETRIES      = 3            # API retry attempts
SG_WINDOW        = 11           # Savitzky-Golay smoothing window
SG_POLYORDER     = 2


# ─────────────────────────────────────────────────────────────
# PREDEFINED CORRIDOR WAYPOINTS
# ─────────────────────────────────────────────────────────────
# These follow existing NH/railway alignments — realistic for
# maglev planning (land acquisition follows existing corridors).
# Format: list of [lon, lat] for ORS API.
#
# To add a new route:
#   1. Pick intermediate cities along the realistic corridor
#   2. Find their [lon, lat] from Google Maps
#   3. Add an entry below

CORRIDORS = {
    "bangalore_chennai": {
        "name": "Bangalore → Chennai",
        "waypoints": [
            [77.5946, 12.9716],   # Bangalore KSR station area
            [77.8253, 12.7437],   # Hosur (NH-44, avoids Electronic City curves)
            [78.2132, 12.5357],   # Krishnagiri (plateau crossing, ~920m elevation)
            [79.1333, 12.9165],   # Vellore (Eastern Ghats descent)
            [79.3320, 12.9224],   # Ranipet (FIXED: was 13.3283 — wrong lat caused 840km detour)
            [79.7036, 12.8342],   # Kanchipuram (plains approach)
            [80.2707, 13.0827],   # Chennai Central area
        ],
        "notes": "Follows NH-44 alignment through Eastern Ghats (~346 km road)"
    },
    "delhi_mumbai": {
        "name": "Delhi → Mumbai",
        "waypoints": [
            [77.2090, 28.6139],   # Delhi Hazrat Nizamuddin
            [76.8343, 28.4595],   # Gurugram
            [76.6141, 27.5530],   # Rewari
            [74.8723, 26.9124],   # Ajmer
            [73.8567, 24.5854],   # Chittorgarh
            [73.1812, 22.3144],   # Vadodara
            [72.8777, 19.0760],   # Mumbai CSMT area
        ],
        "notes": "Follows NH-48 (Delhi-Mumbai Expressway) alignment"
    },
    "delhi_kolkata": {
        "name": "Delhi → Kolkata",
        "waypoints": [
            [77.2090, 28.6139],   # Delhi
            [78.0081, 27.1767],   # Agra
            [80.9462, 26.8467],   # Kanpur
            [82.9739, 25.3176],   # Varanasi
            [84.3408, 25.5941],   # Sasaram
            [85.1376, 25.5941],   # Gaya
            [88.3639, 22.5726],   # Kolkata Howrah
        ],
        "notes": "Follows NH-19 Yamuna-Ganga doab alignment"
    },
    "mumbai_ahmedabad": {
        "name": "Mumbai → Ahmedabad",
        "waypoints": [
            [72.8777, 19.0760],   # Mumbai
            [72.9781, 19.6633],   # Virar
            [72.9667, 20.5992],   # Surat
            [72.8311, 21.1702],   # Bharuch
            [72.6369, 22.3072],   # Anand
            [72.5714, 23.0225],   # Ahmedabad
        ],
        "notes": "MAHSR corridor (bullet train alignment approved)"
    },
}


# ─────────────────────────────────────────────────────────────
# 1. ROUTE + ELEVATION FETCH  (single ORS call, 3D geometry)
# ─────────────────────────────────────────────────────────────

def fetch_route_with_elevation(waypoints: list, retries: int = MAX_RETRIES) -> tuple:
    """
    Fetch route geometry WITH elevation from ORS in a single API call.

    ORS supports elevation=True which returns [lon, lat, elevation_m] triplets
    directly in the GeoJSON geometry — derived from SRTM 30m data internally.

    This completely replaces:
      - get_route_coords() + get_elevations() (two separate API calls)
      - open-elevation.com (which was timing out)
      - geodesic_interpolate() (straight line — not realistic)

    The corridor waypoints constrain the route to follow existing NH/railway
    alignments, which is realistic for maglev planning and avoids the 15-25%
    detour of pure road routing while keeping corridor fidelity.

    Args:
        waypoints: list of [lon, lat] pairs defining corridor via-points
        retries:   number of retry attempts on failure

    Returns:
        (coords, elevations) where:
          coords     = list of (lat, lon) tuples
          elevations = list of elevation values in metres (same length)
    """
    headers = {
        "Authorization": ORS_API_KEY,
        "Content-Type":  "application/json",
    }
    body = {
        "coordinates":       waypoints,
        "elevation":         True,       # KEY: returns [lon, lat, elev] triplets
        "geometry_simplify": False,      # keep full resolution
        "continue_straight": True,       # avoid U-turns
        "instructions":      False,      # we don't need turn instructions
    }

    last_error = None
    for attempt in range(retries):
        try:
            res = requests.post(ORS_URL, json=body, headers=headers, timeout=30)
            res.raise_for_status()
            data = res.json()

            if "routes" not in data:
                raise ValueError(f"ORS error: {data}")

            geometry   = data["routes"][0]["geometry"]
            raw_coords = convert.decode_polyline(geometry, is3d=True)["coordinates"]
            # raw_coords is now [[lon, lat, elev_m], ...]

            raw_coords = raw_coords[::DOWNSAMPLE_STEP]

            coords     = [(pt[1], pt[0]) for pt in raw_coords]   # (lat, lon)
            elevations = [float(pt[2]) for pt in raw_coords]     # metres

            print(f"  ORS returned {len(coords)} points (after {DOWNSAMPLE_STEP}x downsample)")
            print(f"  Elevation source: ORS built-in SRTM (no separate API needed)")
            return coords, elevations

        except requests.exceptions.Timeout:
            last_error = "timeout"
        except requests.exceptions.HTTPError as e:
            last_error = f"HTTP {e.response.status_code}"
            # 403 / 401 = auth error, no point retrying
            if e.response.status_code in (401, 403):
                raise RuntimeError(
                    f"ORS auth failed ({e.response.status_code}). "
                    "Check your API key at https://openrouteservice.org/dev/#/home"
                ) from e
        except Exception as e:
            last_error = str(e)

        wait = 2 ** attempt
        print(f"  Attempt {attempt+1}/{retries} failed ({last_error}). Retrying in {wait}s...")
        time.sleep(wait)

    raise RuntimeError(
        f"ORS route fetch failed after {retries} attempts. Last error: {last_error}"
    )


# ─────────────────────────────────────────────────────────────
# 2. ELEVATION SMOOTHING
# ─────────────────────────────────────────────────────────────

def smooth_elevations(elevations: list) -> list:
    """
    Savitzky-Golay smoothing to remove SRTM noise while preserving
    real terrain features (ridge crossings, ghats climbs).

    mode='mirror' avoids the zero-padding boundary artifact that
    np.convolve mode='same' produces at route start/end.
    """
    arr = np.array(elevations, dtype=float)
    if len(arr) > SG_WINDOW:
        arr = savgol_filter(arr, window_length=SG_WINDOW,
                            polyorder=SG_POLYORDER, mode="mirror")
    return arr.tolist()


# ─────────────────────────────────────────────────────────────
# 3. DISTANCE
# ─────────────────────────────────────────────────────────────

def haversine(p1: tuple, p2: tuple) -> float:
    R = 6_371_000
    lat1, lon1 = map(math.radians, p1)
    lat2, lon2 = map(math.radians, p2)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 2 * R * math.asin(math.sqrt(max(0.0, a)))


# ─────────────────────────────────────────────────────────────
# 4. CURVATURE  (cos-corrected longitude scale)
# ─────────────────────────────────────────────────────────────

def compute_radius(p1: tuple, p2: tuple, p3: tuple) -> float | None:
    """
    Circumradius of triangle formed by three (lat, lon) points.
    Longitude scale corrected for latitude to avoid phantom curves.
    """
    mean_lat  = (p1[0] + p2[0] + p3[0]) / 3.0
    lat_scale = 110_540.0
    lon_scale = 111_320.0 * math.cos(math.radians(mean_lat))

    x1, y1 = p1[1]*lon_scale, p1[0]*lat_scale
    x2, y2 = p2[1]*lon_scale, p2[0]*lat_scale
    x3, y3 = p3[1]*lon_scale, p3[0]*lat_scale

    A, B = x2-x1, y2-y1
    C, D = x3-x1, y3-y1
    G = 2*(A*(y3-y2) - B*(x3-x2))

    if abs(G) < 1e-6:
        return None

    ux = (D*(A*A+B*B) - B*(C*C+D*D)) / G
    uy = (A*(C*C+D*D) - C*(A*A+B*B)) / G
    return math.sqrt(ux**2 + uy**2)


# ─────────────────────────────────────────────────────────────
# 5. TEMPERATURE ESTIMATE
# ─────────────────────────────────────────────────────────────

def estimate_temperature(lat: float, altitude_m: float) -> float:
    if lat > 28:
        base = 28.0    # North India
    elif lat > 22:
        base = 30.0    # Central Deccan
    elif lat > 15:
        base = 28.0    # Karnataka plateau
    else:
        base = 29.0    # South / coastal
    return round(base - 0.0065 * altitude_m, 1)


# ─────────────────────────────────────────────────────────────
# 6. SEGMENT BUILDER
# ─────────────────────────────────────────────────────────────

def build_segments(coords: list, elevations: list) -> list:
    """
    Accumulate coordinate + elevation samples into physics-model segments.
    Each segment is 400m of accumulated distance with:
      - mean altitude and temperature over the window
      - minimum curve radius (conservative / safety-relevant)
      - signed elevation change (dh)
    Last partial segment is always flushed (not discarded).
    """
    segments = []
    speed = CRUISE_SPEED_KMH / 3.6
    n = len(coords)

    acc_dist  = 0.0
    acc_dh    = 0.0
    acc_alts  = []
    acc_radii = []
    acc_lats  = []

    for i in range(n - 1):
        p1, p2 = coords[i], coords[i+1]
        d  = haversine(p1, p2)
        dh = elevations[i+1] - elevations[i]

        acc_dist += d
        acc_dh   += dh
        acc_alts.append(elevations[i])
        acc_lats.append(p1[0])

        if i < n - 2:
            R = compute_radius(p1, p2, coords[i+2])
            if R is not None and R > 100:
                acc_radii.append(R)

        should_flush = (acc_dist >= TARGET_SEG_LEN) or (i == n - 2)

        if should_flush and acc_dist > 1.0:
            seg_radius = max(min(acc_radii), MIN_RAIL_RADIUS) if acc_radii else MIN_RAIL_RADIUS
            mean_alt   = float(np.mean(acc_alts))
            mean_lat   = float(np.mean(acc_lats))
            temp       = estimate_temperature(mean_lat, mean_alt)

            segments.append({
                "d"              : acc_dist,
                "dh"             : acc_dh,
                "v"              : speed,
                "curve_radius_m" : seg_radius,
                "temp_c"         : temp,
                "altitude_m"     : mean_alt,
                "tunnel"         : False,
            })

            acc_dist  = 0.0
            acc_dh    = 0.0
            acc_alts  = []
            acc_radii = []
            acc_lats  = []

    return segments


# ─────────────────────────────────────────────────────────────
# 7. MAIN
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # ── Select corridor ─────────────────────────────────────────
    ROUTE_KEY = "bangalore_chennai"   # change to any key in CORRIDORS dict
    corridor  = CORRIDORS[ROUTE_KEY]

    print(f"Route: {corridor['name']}")
    print(f"Alignment: {corridor['notes']}")
    print(f"Waypoints: {len(corridor['waypoints'])} via-points")
    print()

    # ── Fetch route + elevation in ONE ORS call ──────────────────
    print("Fetching route + elevation from ORS (single request)...")
    coords, elevations = fetch_route_with_elevation(corridor["waypoints"])

    total_dist_raw = sum(haversine(coords[i], coords[i+1]) for i in range(len(coords)-1))
    print(f"  Route distance: {total_dist_raw/1000:.1f} km")
    print(f"  Elevation range: {min(elevations):.0f} – {max(elevations):.0f} m")

    # ── Smooth elevations ────────────────────────────────────────
    print("\nSmoothing elevation profile...")
    elevations = smooth_elevations(elevations)
    print(f"  Smoothed range: {min(elevations):.0f} – {max(elevations):.0f} m")

    # ── Build physics segments ───────────────────────────────────
    print(f"\nBuilding segments (target {TARGET_SEG_LEN}m each)...")
    segments = build_segments(coords, elevations)
    total_dist = sum(s["d"] for s in segments)
    print(f"  Segments: {len(segments)}")
    print(f"  Total distance: {total_dist/1000:.1f} km")

    # ── Run physics model ────────────────────────────────────────
    from segment_model import compute_total_energy, energy_per_km

    print("\nRunning physics model...")
    result = compute_total_energy(segments)

    print("\n" + "="*55)
    print(f"  {corridor['name'].upper()}  |  Maglev Energy")
    print("="*55)
    print(f"  Distance      : {total_dist/1000:.1f} km")
    print(f"  Total energy  : {result['total_kWh']:,.0f} kWh")
    print(f"  Energy/km     : {energy_per_km(result, total_dist):.1f} kWh/km")
    print(f"  Regen saved   : {result['regen_total_J']/3_600_000:.0f} kWh")
    print()
    print("  Component breakdown:")
    for k, v in result["breakdown"].items():
        pct  = 100 * v / result["total_J"] if result["total_J"] > 0 else 0
        sign = "-" if k == "regen" else " "
        print(f"    {sign}{k:<8} : {v/3_600_000:>8,.0f} kWh  ({pct:4.1f}%)")
    print("="*55)
    print(f"\n  Note: +15-25% expected in real ops (accel/decel not modelled yet)")