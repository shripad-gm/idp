import React from 'react';
import { MapContainer, TileLayer, Polyline, Tooltip } from 'react-leaflet';
import 'leaflet/dist/leaflet.css';

const CORRIDOR_ROUTES = {
  delhi_mumbai: [[28.6139, 77.2090], [28.4595, 76.8343], [27.5530, 76.6141], [26.9124, 74.8723], [24.5854, 73.8567], [22.3144, 73.1812], [19.0760, 72.8777]],
  bangalore_chennai: [[12.9716, 77.5946], [12.7437, 77.8253], [12.5357, 78.2132], [12.9165, 79.1333], [12.9224, 79.3320], [12.8342, 79.7036], [13.0827, 80.2707]],
  delhi_kolkata: [[28.6139, 77.2090], [27.1767, 78.0081], [26.8467, 80.9462], [25.3176, 82.9739], [25.5941, 84.3408], [25.5941, 85.1376], [22.5726, 88.3639]],
  mumbai_ahmedabad: [[19.0760, 72.8777], [19.6633, 72.9781], [20.5992, 72.9667], [21.1702, 72.8311], [22.3072, 72.6369], [23.0225, 72.5714]]
};

export default function MapVisualization({ corridorKey }) {
  const route = CORRIDOR_ROUTES[corridorKey];
  
  if (!route) return null;

  return (
    <div className="chart-card wide" style={{ padding: 0, overflow: 'hidden' }}>
      <div className="card-title" style={{ margin: '20px 20px 0', border: 'none' }}>Route Visualization</div>
      <MapContainer 
        bounds={route}
        scrollWheelZoom={false}
        style={{ height: 300, width: '100%', borderRadius: '0 0 6px 6px' }}
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <Polyline positions={route} color="#2563eb" weight={4}>
            <Tooltip sticky>Planned Maglev Corridor</Tooltip>
        </Polyline>
      </MapContainer>
    </div>
  );
}
