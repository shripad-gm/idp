import React, { useState, useEffect } from 'react';
import Sidebar from './components/Sidebar';
import Dashboard from './components/Dashboard';
import ChatPanel from './components/ChatPanel';
import { fetchRouteSegments, computeEnergyProfile } from './services/api';
import { calculateLocalPhysics } from './services/localPhysics';

const CORRIDOR_KM = {
  delhi_mumbai: 1400,
  bangalore_chennai: 346,
  delhi_kolkata: 1500,
  mumbai_ahmedabad: 534
};

export default function App() {
  const [params, setParams] = useState({
    corridor: 'delhi_mumbai',
    speed: 500,
    stops: 3,
    wind: 0,
    occ: 70,
    season: 'monsoon',
    system: 'EDS'
  });

  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);

  const runSimulation = async () => {
    setLoading(true);
    let gradeKwh = 0;
    let regenKwh = 0;
    const km = CORRIDOR_KM[params.corridor];
    
    try {
      const routeData = await fetchRouteSegments(params.corridor, Number(params.speed));
      if (routeData) {
        gradeKwh = routeData.grade_energy_kwh || 0;
        regenKwh = routeData.regen_grade_kwh || 0;
      }

      const profileData = await computeEnergyProfile({
        total_distance_m: km * 1000,
        cruise_speed_kmh: Number(params.speed),
        n_intermediate_stops: Number(params.stops),
        wind_speed_mps: Number(params.wind),
        occupancy_fraction: Number(params.occ) / 100,
        avg_temp_c: params.season === 'summer' ? 42 : params.season === 'monsoon' ? 30 : 15,
        avg_altitude_m: 300,
        grade_energy_kwh: gradeKwh,
        regen_grade_kwh: regenKwh
      });

      if (profileData) {
        profileData.regen = Math.abs(profileData.breakdown_kWh.regen_total || 0);
        setResult(profileData);
      } else {
        throw new Error('Fallback to local');
      }
    } catch (e) {
      const fallback = calculateLocalPhysics(km, Number(params.speed), Number(params.stops), Number(params.wind), Number(params.occ)/100, params.season, params.system);
      setResult(fallback);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    runSimulation();
  }, []);

  const chatContext = result ? {
    corridor: params.corridor,
    distance_km: result.distance_km || CORRIDOR_KM[params.corridor],
    speed_kmh: params.speed,
    total_kWh: Math.round(result.total_kWh),
    kWh_per_km: result.kWh_per_km?.toFixed(1),
    n_stops: params.stops,
    occupancy_pct: params.occ,
    wind_mps: params.wind,
    season: params.season,
    breakdown: result.breakdown_kWh,
  } : null;

  return (
    <div className="layout">
      <Sidebar params={params} setParams={setParams} onRun={runSimulation} loading={loading} />
      <div style={{ display: 'flex', flexDirection: 'column' }}>
        <Dashboard result={result} params={params} />
        <div style={{ padding: '0 32px 32px' }}>
          <ChatPanel context={chatContext} />
        </div>
      </div>
    </div>
  );
}
