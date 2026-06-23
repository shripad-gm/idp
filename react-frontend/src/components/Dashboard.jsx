import React from 'react';
import { Chart as ChartJS, ArcElement, Tooltip, Legend, CategoryScale, LinearScale, PointElement, LineElement, Filler } from 'chart.js';
import { Doughnut, Line } from 'react-chartjs-2';
import MapVisualization from './MapVisualization';
import { calculateLocalPhysics } from '../services/localPhysics';

ChartJS.register(ArcElement, Tooltip, Legend, CategoryScale, LinearScale, PointElement, LineElement, Filler);

export default function Dashboard({ result, params }) {
  if (!result) return <div className="no-data" style={{textAlign:'center', marginTop:100, color:'#64748b'}}>Select parameters and Run Physics Model to see analysis.</div>;

  const { breakdown_kWh, distance_km, kWh_per_km, total_kWh, regen } = result;

  const donutData = {
    labels: ['Accel KE', 'Aero Drag', 'Eddy Drag', 'Hotel/Cryo', 'Grade'],
    datasets: [{
      data: [
        Math.max(breakdown_kWh.acceleration_ke || 0, 0),
        Math.max(breakdown_kWh.aero_drag || 0, 0),
        Math.max(breakdown_kWh.eddy_drag || 0, 0),
        Math.max(breakdown_kWh.hotel_base || 0, 0),
        Math.max(breakdown_kWh.grade || 0, 0)
      ],
      backgroundColor: ['#7c3aed', '#2563eb', '#0891b2', '#64748b', '#ea580c'],
      borderWidth: 2,
      borderColor: '#ffffff',
      hoverOffset: 4
    }]
  };

  const speeds = [300, 350, 400, 450, 500, 550, 600];
  const vals = speeds.map(s => {
    const r = calculateLocalPhysics(distance_km || 1400, s, Number(params.stops), Number(params.wind), Number(params.occ)/100, params.season, params.system);
    return Number(r.kWh_per_km.toFixed(1));
  });

  const speedCurve = {
    labels: speeds.map(s => s + ' km/h'),
    datasets: [{
      label: 'kWh/km',
      data: vals,
      borderColor: '#0891b2',
      backgroundColor: 'rgba(8,145,178,0.1)',
      fill: true,
      tension: 0.4
    }]
  };

  const items = [
    { label: 'Acceleration KE', key: 'acceleration_ke', color: '#7c3aed' },
    { label: 'Aerodynamic drag', key: 'aero_drag', color: '#2563eb' },
    { label: 'Eddy current drag', key: 'eddy_drag', color: '#0891b2' },
    { label: 'Hotel + cryo', key: 'hotel_base', color: '#64748b' },
    { label: 'Grade work', key: 'grade', color: '#ea580c' },
    { label: 'Regen recovered', key: 'regen_total', color: '#16a34a', neg: true },
  ];

  const maxVal = Math.max(...items.filter(i => !i.neg).map(i => Math.abs(breakdown_kWh[i.key] || 0)));

  return (
    <div className="main">
      <div className="main-header">
        <div>
          <h1 style={{fontSize: 22, fontWeight: 700, marginBottom: 4, color: '#1e293b'}}>Energy Demand Analysis</h1>
          <p style={{fontSize: 14, color: '#475569'}}>{params.corridor.replace('_', ' ').toUpperCase()} — Physics Model Result</p>
        </div>
        <div className="status-badge">
          <div className="status-dot"></div> API Connected
        </div>
      </div>

      <div style={{display:'flex', gap:8, flexWrap:'wrap', marginBottom:24}}>
        {Object.entries(params).map(([k, v]) => (
          <span key={k} style={{fontSize: 12, padding:'4px 12px', background:'#e0f2fe', color:'#0369a1', borderRadius:20, fontWeight:600}}>{k}: {v}</span>
        ))}
      </div>

      <div className="metrics">
        <div className="metric-card">
          <div className="m-label">Total energy</div>
          <div className="m-value">{Math.round(total_kWh).toLocaleString()}</div>
          <div className="m-unit">kWh</div>
        </div>
        <div className="metric-card amber">
          <div className="m-label">Specific energy</div>
          <div className="m-value">{kWh_per_km.toFixed(1)}</div>
          <div className="m-unit">kWh / km</div>
        </div>
        <div className="metric-card green">
          <div className="m-label">Regen recovered</div>
          <div className="m-value">{Math.round(regen || Math.abs(breakdown_kWh.regen_total || 0)).toLocaleString()}</div>
          <div className="m-unit">kWh</div>
        </div>
        <div className="metric-card purple">
          <div className="m-label">Distance</div>
          <div className="m-value">{Math.round(distance_km).toLocaleString()}</div>
          <div className="m-unit">km (ORS)</div>
        </div>
      </div>

      <div className="charts-grid">
        <div className="chart-card">
          <div className="card-title">Energy Component Breakdown</div>
          <table className="breakdown-table">
            <tbody>
              {items.map(item => {
                const val = breakdown_kWh[item.key] || 0;
                const abs = Math.abs(val);
                const pct = total_kWh > 0 ? (abs / total_kWh * 100).toFixed(1) : 0;
                const w = maxVal > 0 ? (abs / maxVal * 100).toFixed(1) : 0;
                return (
                  <tr key={item.key}>
                    <td>
                      {item.label}
                      <div className="bar-bg"><div className={`bar-fg ${item.neg ? 'neg' : ''}`} style={{width: `${w}%`, background: item.color}}></div></div>
                    </td>
                    <td style={{fontSize: 12}}>{pct}%</td>
                    <td>{item.neg ? '−' : ''}{Math.round(abs).toLocaleString()} kWh</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="chart-card">
          <div className="card-title">Component Share (kWh)</div>
          <div style={{height: 220, display:'flex', justifyContent:'center'}}>
            <Doughnut data={donutData} options={{ maintainAspectRatio: false, cutout: '65%', plugins: { legend: { display: false } } }} />
          </div>
        </div>

        <MapVisualization corridorKey={params.corridor} />

        <div className="chart-card wide">
          <div className="card-title">Sensitivity: Speed vs Energy/km</div>
          <div style={{height: 200}}>
            <Line data={speedCurve} options={{ maintainAspectRatio: false, plugins: { legend: { display: false } } }} />
          </div>
        </div>
      </div>
    </div>
  );
}
