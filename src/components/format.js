// Number/unit formatting. Never turns missing values into zero.
export const NO_DATA = 'No data';

export const isNum = (v) => typeof v === 'number' && Number.isFinite(v);

function groupInt(n) {
  // R 1 234 style: thin non-breaking space as thousands separator
  return Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
}

export function fmtNumber(v, dp = 0) {
  if (!isNum(v)) return NO_DATA;
  const [i, d] = Math.abs(v).toFixed(dp).split('.');
  const s = i.replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  return `${v < 0 ? '-' : ''}${s}${d ? '.' + d : ''}`;
}

export function fmtRands(v) {
  if (!isNum(v)) return NO_DATA;
  const a = Math.abs(v);
  const sign = v < 0 ? '-' : '';
  if (a >= 1e9) return `${sign}R ${(a / 1e9).toFixed(1)}bn`;
  if (a >= 1e6) return `${sign}R ${(a / 1e6).toFixed(1)}m`;
  return `${sign}R ${groupInt(a)}`;
}

export function unitKind(unit) {
  const u = String(unit || '').toLowerCase().trim();
  if (!u) return 'number';
  if (u.includes('%') || u === 'percent' || u === 'pct') return 'pct';
  if (u.includes('day')) return 'days';
  if (u.includes('month')) return 'months';
  if (u === 'r' || u.startsWith('r/') || u.startsWith('r ') || u.startsWith('rand') || u.startsWith('zar')) return 'rands';
  if (u.includes('per km') || u.startsWith('/km')) return 'per_km2';
  if (u.includes('km')) return 'km2';
  if (u === 'people' || u === 'persons' || u === 'count' || u === 'households') return 'count';
  return 'other';
}

// Format a value with its unit.
export function fmtValue(v, unit) {
  if (!isNum(v)) return NO_DATA;
  switch (unitKind(unit)) {
    case 'rands': return fmtRands(v);
    case 'pct': return `${fmtNumber(v, 1)}%`;
    case 'days': return `${fmtNumber(v, 0)} days`;
    case 'months': return `${fmtNumber(v, 1)} months`;
    case 'km2': return `${fmtNumber(v, v < 100 ? 1 : 0)} km²`;
    case 'per_km2': return `${fmtNumber(v, v < 100 ? 1 : 0)} /km²`;
    case 'count': return fmtNumber(v, 0);
    case 'other': return `${fmtNumber(v, Math.abs(v) < 100 ? 2 : 0)} ${unit}`;
    default: return fmtNumber(v, Math.abs(v) < 100 ? 2 : 0);
  }
}

// Compact axis label (no unit text for large values)
export const fmtPct = (v, dp = 1) => (isNum(v) ? `${fmtNumber(v, dp)}%` : NO_DATA);

export function ordinal(n) {
  if (!isNum(n)) return NO_DATA;
  const r = Math.round(n);
  const s = ['th', 'st', 'nd', 'rd'];
  const v = r % 100;
  return `${r}${s[(v - 20) % 10] || s[v] || s[0]}`;
}

export const fmtDate = (s) => {
  if (!s) return '—';
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? String(s) : d.toISOString().slice(0, 10);
};

export const FAMILY_ORDER = ['demand', 'spend', 'staffing_proxy', 'infrastructure', 'financial_health', 'service_access'];
export const FAMILY_LABEL = {
  demand: 'Demand',
  spend: 'Spend',
  staffing_proxy: 'Staffing (proxy)',
  infrastructure: 'Infrastructure',
  financial_health: 'Financial health',
  service_access: 'Service access',
};

export const FLAG_LABEL = {
  peer_outlier_high: 'Peer outlier (high)',
  peer_outlier_low: 'Peer outlier (low)',
  outside_treasury_norm: 'Outside Treasury norm',
  red_flag: 'Red flag',
};

export function normText(r) {
  const lo = isNum(r.norm_low), hi = isNum(r.norm_high);
  if (!lo && !hi) return null;
  const f = (x) => fmtValue(x, r.unit);
  if (lo && hi) return `${f(r.norm_low)} – ${f(r.norm_high)}`;
  if (hi) return `≤ ${f(r.norm_high)}`;
  return `≥ ${f(r.norm_low)}`;
}
