// All network access for the UI lives here. Contract: docs/contracts.md section 4.
import * as mock from './mock.js';

const params = new URLSearchParams(window.location.search);
export const MOCK =
  params.get('mock') === '1' || import.meta.env.VITE_MOCK === '1';

function qs(obj = {}) {
  const p = new URLSearchParams();
  Object.entries(obj).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') p.set(k, v);
  });
  const s = p.toString();
  return s ? `?${s}` : '';
}

async function get(path, query) {
  const res = await fetch(`/api${path}${qs(query)}`, {
    headers: { Accept: 'application/json' },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (body && body.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
    } catch (_) { /* ignore */ }
    const err = new Error(`${res.status}: ${detail}`);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

const enc = encodeURIComponent;

export const api = MOCK
  ? mock
  : {
      health: () => get('/health'),
      meta: () => get('/meta'),
      municipalities: (q = {}) => get('/municipalities', { status: 'active', ...q }),
      municipality: (code) => get(`/municipalities/${enc(code)}`),
      peerGroups: () => get('/peer-groups'),
      peerGroup: (id) => get(`/peer-groups/${enc(id)}`),
      flags: (q = {}) => get('/flags', q),
      missingData: () => get('/missing-data'),
      distribution: (ratioId, peerGroup) =>
        get(`/ratios/${enc(ratioId)}/distribution`, { peer_group: peerGroup }),
    };
