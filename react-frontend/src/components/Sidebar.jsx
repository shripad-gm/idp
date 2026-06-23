import React from 'react';

const CORRIDORS = [
  { key: 'delhi_mumbai', name: 'Delhi → Mumbai', meta: '~1,400 km · NH-48' },
  { key: 'bangalore_chennai', name: 'Bangalore → Chennai', meta: '~346 km · NH-44 · Eastern Ghats' },
  { key: 'delhi_kolkata', name: 'Delhi → Kolkata', meta: '~1,500 km · NH-19 · Gangetic' },
  { key: 'mumbai_ahmedabad', name: 'Mumbai → Ahmedabad', meta: '~534 km · MAHSR approved' }
];

export default function Sidebar({ params, setParams, onRun, loading }) {
  const handleChange = (e) => {
    const { name, value } = e.target;
    setParams(prev => ({ ...prev, [name]: value }));
  };

  return (
    <aside className="sidebar">
      <div className="sidebar-header">
        <div className="logo-title">Maglev Energy Prediction</div>
        <div className="logo-sub">Indian HSR Corridor Analysis</div>
      </div>

      <div className="sidebar-section">
        <div className="sidebar-label">Corridor</div>
        {CORRIDORS.map(c => (
          <button
            key={c.key}
            className={`corridor-btn ${params.corridor === c.key ? 'active' : ''}`}
            onClick={() => setParams(prev => ({ ...prev, corridor: c.key }))}
          >
            <span className="c-name">{c.name}</span>
            <span className="c-meta">{c.meta}</span>
          </button>
        ))}
      </div>

      <div className="sidebar-section" style={{ flex: 1, paddingBottom: 16 }}>
        <div className="sidebar-label">Parameters</div>

        <div className="ctrl-row">
          <div className="ctrl-top">
            <span className="ctrl-label">Cruise speed</span>
            <span className="ctrl-val">{params.speed} km/h</span>
          </div>
          <input type="range" name="speed" min="300" max="600" step="10" value={params.speed} onChange={handleChange} />
        </div>

        <div className="ctrl-row">
          <div className="ctrl-top">
            <span className="ctrl-label">Intermediate stops</span>
            <span className="ctrl-val">{params.stops}</span>
          </div>
          <input type="range" name="stops" min="0" max="8" step="1" value={params.stops} onChange={handleChange} />
        </div>

        <div className="ctrl-row">
          <div className="ctrl-top">
            <span className="ctrl-label">Headwind speed</span>
            <span className="ctrl-val">{params.wind >= 0 ? '+' : ''}{params.wind} m/s</span>
          </div>
          <input type="range" name="wind" min="-15" max="25" step="1" value={params.wind} onChange={handleChange} />
        </div>

        <div className="ctrl-row">
          <div className="ctrl-top">
            <span className="ctrl-label">Seat occupancy</span>
            <span className="ctrl-val">{params.occ}%</span>
          </div>
          <input type="range" name="occ" min="20" max="100" step="5" value={params.occ} onChange={handleChange} />
        </div>

        <div className="ctrl-row">
          <div className="ctrl-top"><span className="ctrl-label">Season</span></div>
          <select name="season" value={params.season} onChange={handleChange}>
            <option value="summer">Summer (38–44°C)</option>
            <option value="monsoon">Monsoon (28–34°C)</option>
            <option value="winter">Winter (10–20°C)</option>
          </select>
        </div>

        <div className="ctrl-row">
          <div className="ctrl-top"><span className="ctrl-label">System type</span></div>
          <select name="system" value={params.system} onChange={handleChange}>
            <option value="EDS">EDS — Superconducting (k=1e-5)</option>
            <option value="EMS">EMS — Transrapid-style (k=2e-6)</option>
          </select>
        </div>
      </div>

      <button className="run-btn" onClick={onRun} disabled={loading}>
        {loading ? 'Computing...' : '⟶ Run Physics Model'}
      </button>
    </aside>
  );
}
