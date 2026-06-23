"""
api/app.py — FastAPI backend for Maglev Energy Prediction System
Indian Maglev IDP Project
"""

import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional
import requests as req

import physics_engine.physics_constants
from physics_engine.segment_model  import air_density, compute_total_energy, energy_per_km
from physics_engine.speed_profile import compute_profile_energy
from physics_engine.apiLoc import fetch_route_with_elevation, smooth_elevations, build_segments

app = FastAPI(
    title="Maglev Energy Prediction API",
    description="Physics-based energy demand prediction for Indian maglev corridors",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─────────────────────────────────────────────────────────────
# PYDANTIC MODELS
# ─────────────────────────────────────────────────────────────

class Segment(BaseModel):
    d:               float = Field(...,  description="Distance (m)")
    dh:              float = Field(0.0,  description="Elevation change (m)")
    v:               float = Field(...,  description="Speed (m/s)")
    tunnel:          bool  = Field(False)
    temp_c:          float = Field(30.0)
    altitude_m:      float = Field(300.0)
    curve_radius_m:  Optional[float] = Field(None)

class SegmentsRequest(BaseModel):
    segments: list[Segment]

class ProfileRequest(BaseModel):
    total_distance_m:     float = Field(...)
    cruise_speed_kmh:     float = Field(500)
    n_intermediate_stops: int   = Field(0)
    wind_speed_mps:       float = Field(0.0)
    occupancy_fraction:   float = Field(0.7)
    avg_temp_c:           float = Field(35.0)
    avg_altitude_m:       float = Field(300.0)
    grade_energy_kwh:     float = Field(0.0,  description="Net grade energy from segment model (kWh, signed)")
    regen_grade_kwh:      float = Field(0.0,  description="Slope regen from segment model (kWh)")

class RouteRequest(BaseModel):
    corridor_key:     Optional[str]              = Field(None)
    waypoints:        Optional[list[list[float]]] = Field(None)
    cruise_speed_kmh: float                      = Field(500)

class PredictRequest(BaseModel):
    corridor_key:         str   = Field(...)
    cruise_speed_kmh:     float = Field(500)
    n_intermediate_stops: int   = Field(0)
    wind_speed_mps:       float = Field(0.0)
    occupancy_fraction:   float = Field(0.7)
    season:               str   = Field("summer")

class ChatRequest(BaseModel):
    message:   str
    context:   Optional[dict] = Field(None)

# ─────────────────────────────────────────────────────────────
# CORRIDORS DATA
# ─────────────────────────────────────────────────────────────

CORRIDORS = {
    "bangalore_chennai": {
        "name": "Bangalore → Chennai",
        "waypoints": [[77.5946,12.9716],[77.8253,12.7437],[78.2132,12.5357],
                      [79.1333,12.9165],[79.3320,12.9224],[79.7036,12.8342],[80.2707,13.0827]],
        "approx_km": 346, "notes": "NH-44, Eastern Ghats crossing"
    },
    "delhi_mumbai": {
        "name": "Delhi → Mumbai",
        "waypoints": [[77.2090,28.6139],[76.8343,28.4595],[76.6141,27.5530],
                      [74.8723,26.9124],[73.8567,24.5854],[73.1812,22.3144],[72.8777,19.0760]],
        "approx_km": 1400, "notes": "NH-48, Delhi-Mumbai Expressway"
    },
    "delhi_kolkata": {
        "name": "Delhi → Kolkata",
        "waypoints": [[77.2090,28.6139],[78.0081,27.1767],[80.9462,26.8467],
                      [82.9739,25.3176],[84.3408,25.5941],[85.1376,25.5941],[88.3639,22.5726]],
        "approx_km": 1500, "notes": "NH-19, Gangetic plains"
    },
    "mumbai_ahmedabad": {
        "name": "Mumbai → Ahmedabad",
        "waypoints": [[72.8777,19.0760],[72.9781,19.6633],[72.9667,20.5992],
                      [72.8311,21.1702],[72.6369,22.3072],[72.5714,23.0225]],
        "approx_km": 534, "notes": "MAHSR approved corridor"
    },
}

SEASON_TEMP = {"summer": 42, "monsoon": 30, "winter": 15}

# ─────────────────────────────────────────────────────────────
# ENDPOINTS
# ─────────────────────────────────────────────────────────────

@app.get("/")
def root():
    return {"status": "ok", "service": "Maglev Energy Prediction API", "version": "1.1.0"}


@app.get("/corridors")
def list_corridors():
    return {
        key: {
            "name": v["name"],
            "approx_km": v["approx_km"],
            "notes": v["notes"],
            "n_waypoints": len(v["waypoints"]),
        }
        for key, v in CORRIDORS.items()
    }


@app.post("/energy/compute")
def compute_energy(req_body: SegmentsRequest):
    """Physics-only energy for a given list of segments."""
    segments = [s.model_dump() for s in req_body.segments]
    result   = compute_total_energy(segments)
    total_d  = sum(s["d"] for s in segments)

    return {
        "total_kWh"    : round(result["total_kWh"], 2),
        "kWh_per_km"   : round(energy_per_km(result, total_d), 2),
        "total_km"     : round(total_d / 1000, 2),
        "regen_kWh"    : round(result["regen_total_J"] / 3_600_000, 2),
        "n_segments"   : len(segments),
        "breakdown_kWh": {
            k: round(v / 3_600_000, 2)
            for k, v in result["breakdown"].items()
        },
    }


@app.post("/energy/profile")
def compute_with_profile(req_body: ProfileRequest):
    """
    Full journey energy with speed profile, wind, and occupancy.
    grade_energy_kwh and regen_grade_kwh should be populated from
    a prior /route/segments call so that terrain is reflected.
    """
    rho = air_density(req_body.avg_temp_c, req_body.avg_altitude_m)

    result = compute_profile_energy(
        total_distance_m     = req_body.total_distance_m,
        cruise_speed_mps     = req_body.cruise_speed_kmh / 3.6,
        rho                  = rho,
        n_intermediate_stops = req_body.n_intermediate_stops,
        wind_speed_mps       = req_body.wind_speed_mps,
        occupancy_fraction   = req_body.occupancy_fraction,
        grade_energy_J       = req_body.grade_energy_kwh * 3_600_000,
        regen_grade_J        = req_body.regen_grade_kwh  * 3_600_000,
    )

    return {
        "total_kWh"    : round(result["total_kWh"], 1),
        "kWh_per_km"   : round(result["kWh_per_km"], 2),
        "distance_km"  : round(req_body.total_distance_m / 1000, 1),
        "breakdown_kWh": {k: round(v, 1) for k, v in result["breakdown"].items()},
        "parameters"   : {
            "speed_kmh"    : req_body.cruise_speed_kmh,
            "stops"        : req_body.n_intermediate_stops,
            "wind_mps"     : req_body.wind_speed_mps,
            "occupancy_pct": round(req_body.occupancy_fraction * 100),
            "air_density"  : round(rho, 4),
            "grade_kwh"    : req_body.grade_energy_kwh,   # echo back for debug
            "regen_grade_kwh": req_body.regen_grade_kwh,
        },
    }


@app.post("/route/segments")
def fetch_route_segments(req_body: RouteRequest):
    """
    Fetch real-world route segments from ORS + SRTM elevation.

    FIX v1.1: Now returns breakdown_kWh so the frontend can extract
    grade_energy_kwh and regen_grade_kwh to pass to /energy/profile.
    Previously the breakdown was omitted, causing grade=0 in all
    /energy/profile calls.
    """
    if req_body.corridor_key:
        if req_body.corridor_key not in CORRIDORS:
            raise HTTPException(404, f"Unknown corridor. Valid keys: {list(CORRIDORS.keys())}")
        waypoints = CORRIDORS[req_body.corridor_key]["waypoints"]
    elif req_body.waypoints:
        waypoints = req_body.waypoints
    else:
        raise HTTPException(400, "Provide corridor_key or waypoints")

    try:
        coords, elevations = fetch_route_with_elevation(waypoints)
        elevations = smooth_elevations(elevations)
        segments   = build_segments(coords, elevations)
    except Exception as e:
        raise HTTPException(502, f"Route fetch failed: {str(e)}")

    v = req_body.cruise_speed_kmh / 3.6
    for s in segments:
        s["v"] = v

    total_d = sum(s["d"] for s in segments)
    result  = compute_total_energy(segments)

    # ── Build kWh breakdown (key fix: was missing from original response) ──────
    breakdown_kWh = {
        k: round(v_j / 3_600_000, 2)
        for k, v_j in result["breakdown"].items()
    }

    return {
        "corridor"      : req_body.corridor_key,
        "total_km"      : round(total_d / 1000, 1),
        "n_segments"    : len(segments),
        "energy_kWh"    : round(result["total_kWh"], 1),
        "kWh_per_km"    : round(energy_per_km(result, total_d), 2),
        "elevation_min" : round(min(s["altitude_m"] for s in segments), 0),
        "elevation_max" : round(max(s["altitude_m"] for s in segments), 0),
        # ── FIX: expose full breakdown so frontend can extract grade & regen ──
        "breakdown_kWh" : breakdown_kWh,
        # Convenience aliases the frontend reads directly:
        "grade_energy_kwh" : breakdown_kWh.get("grade", 0.0),
        "regen_grade_kwh"  : breakdown_kWh.get("regen", 0.0),
        "segments"      : segments,
    }


@app.post("/predict")
def predict_energy(req_body: PredictRequest):
    """ML-enhanced energy prediction (physics baseline until model is trained)."""
    corridor = CORRIDORS.get(req_body.corridor_key)
    if not corridor:
        raise HTTPException(404, "Unknown corridor")

    temp_c = SEASON_TEMP.get(req_body.season, 35)
    rho    = air_density(temp_c, 300)
    dist_m = corridor["approx_km"] * 1000

    physics_result = compute_profile_energy(
        total_distance_m     = dist_m,
        cruise_speed_mps     = req_body.cruise_speed_kmh / 3.6,
        rho                  = rho,
        n_intermediate_stops = req_body.n_intermediate_stops,
        wind_speed_mps       = req_body.wind_speed_mps,
        occupancy_fraction   = req_body.occupancy_fraction,
    )

    # ── ML INTEGRATION POINT ──────────────────────────────────
    # features = build_feature_vector(req_body)
    # ml_kwh = your_model.predict(features)
    # ─────────────────────────────────────────────────────────

    ml_kwh    = physics_result["total_kWh"]
    ml_source = "physics_baseline"

    return {
        "corridor"     : corridor["name"],
        "predicted_kWh": round(ml_kwh, 1),
        "kWh_per_km"   : round(ml_kwh / (dist_m / 1000), 2),
        "source"       : ml_source,
        "season"       : req_body.season,
        "parameters"   : req_body.model_dump(),
        "physics_breakdown_kWh": {
            k: round(v, 1)
            for k, v in physics_result["breakdown"].items()
        },
    }


@app.post("/chat")
def llm_chat(req_body: ChatRequest):
    """LLM assistant with physics context injection."""
    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not api_key:
        raise HTTPException(500, "ANTHROPIC_API_KEY not set in environment")

    context_str = ""
    if req_body.context:
        ctx = req_body.context
        context_str = f"""
Current simulation state:
- Route: {ctx.get('corridor', 'unknown')}
- Distance: {ctx.get('distance_km', '?')} km
- Speed: {ctx.get('speed_kmh', '?')} km/h
- Energy: {ctx.get('total_kWh', '?')} kWh  ({ctx.get('kWh_per_km', '?')} kWh/km)
- Stops: {ctx.get('n_stops', 0)}
- Occupancy: {ctx.get('occupancy_pct', '?')}%
- Wind: {ctx.get('wind_mps', 0)} m/s
- Source: {ctx.get('source', 'unknown')}
- Breakdown: {ctx.get('breakdown', {})}
"""

    system_prompt = f"""You are an expert in maglev transportation physics and energy demand
prediction for Indian high-speed rail corridors. You assist engineers working on an IDP
(Interdisciplinary Project) building a hybrid physics + ML energy prediction system.

The physics model covers: aerodynamic drag (½ρCdAv²), magnetic eddy current drag (k_eddy·m·v²),
gradient forces, curve resistance, hotel power, cryogenic overhead, and regenerative braking.
The model is calibrated against SCMaglev L0 Yamanashi test line data (41 kWh/km at 500 km/h, 700t).
Train parameters: 450t, 10-car EDS superconducting, Cd=0.09, k_eddy=1×10⁻⁵ m⁻¹.

{context_str}
Be concise, technical, and specific to Indian maglev planning context."""

    response = req.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": "claude-sonnet-4-20250514",
            "max_tokens": 1024,
            "system": system_prompt,
            "messages": [{"role": "user", "content": req_body.message}],
        },
        timeout=30,
    )

    if response.status_code != 200:
        raise HTTPException(502, f"LLM API error: {response.text[:200]}")

    return {
        "reply": response.json()["content"][0]["text"],
        "model": "claude-sonnet-4-20250514",
    }