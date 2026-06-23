const SEASON_TEMP = { summer: 42, monsoon: 30, winter: 15 };
const K_EDDY = { EDS: 1e-5, EMS: 2e-6 };

export function calculateLocalPhysics(distKm, speedKmh, stops, windMps, occFrac, season, system) {
  const v = speedKmh / 3.6;
  const tempC = SEASON_TEMP[season];
  const p = 101325 * Math.exp(-9.80665 * 0.028964 * 300 / (8.31447 * (tempC + 273.15)));
  const rho = p / (287.05 * (tempC + 273.15));
  const m = 450000 + (68 * 10 * occFrac * 70); 
  const Cd = 0.09, A = 11.2, eta = 0.88, regen = 0.65;
  const k_eddy = K_EDDY[system];

  const F_aero = 0.5 * rho * Cd * A * Math.pow(v + windMps, 2);
  const F_eddy = k_eddy * m * v * v;
  const P_prop = (F_aero + F_eddy) * v / eta;
  const P_base = 35000 * 10 + 45000;
  const P_total = P_prop + P_base;
  const kWhKm = P_total / v / 3600;

  const d = distKm * 1000;
  const cruise_kWh = kWhKm * distKm;

  const ke_accel = 0.5 * m * v * v / eta;
  const ke_regen = regen * 0.5 * m * v * v;
  const stopsCost = (stops + 1) * (ke_accel - ke_regen) / 3.6e6;

  const dwell = stops * (P_base + 200000) * 180 / 3.6e6;
  const total = cruise_kWh + stopsCost + dwell;
  const regen_kWh = (stops + 1) * ke_regen / 3.6e6;

  return {
    total_kWh: total,
    kWh_per_km: total / distKm,
    distance_km: distKm,
    regen: regen_kWh,
    breakdown_kWh: {
      acceleration_ke: stopsCost,
      aero_drag: (F_aero * d / eta) / 3.6e6,
      eddy_drag: (F_eddy * d / eta) / 3.6e6,
      hotel_base: (P_base * d / v) / 3.6e6,
      grade: 0,
      regen_total: -regen_kWh,
    }
  };
}
