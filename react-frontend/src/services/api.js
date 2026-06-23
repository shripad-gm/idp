export const API_BASE = 'http://localhost:8000';

export async function fetchRouteSegments(corridorKey, speedKmh) {
  try {
    const resp = await fetch(`${API_BASE}/route/segments`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ corridor_key: corridorKey, cruise_speed_kmh: speedKmh })
    });
    if (!resp.ok) throw new Error('API offline');
    return await resp.json();
  } catch (e) {
    return null;
  }
}

export async function computeEnergyProfile(payload) {
  try {
    const resp = await fetch(`${API_BASE}/energy/profile`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    if (!resp.ok) throw new Error('API offline');
    return await resp.json();
  } catch (e) {
    return null;
  }
}

export async function sendChatMessage(msg, context) {
  const resp = await fetch(`${API_BASE}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message: msg, context })
  });
  if (!resp.ok) throw new Error('API offline');
  return await resp.json();
}
