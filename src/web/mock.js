// MOCK LAYER — only active with ?mock=1 (or VITE_MOCK=1). All values are
// placeholder numbers used to exercise the UI. They are NOT real data.
const delay = (v) => new Promise((r) => setTimeout(() => r(JSON.parse(JSON.stringify(v))), 120));

const munis = [
  { code: 'WC013', name: 'Bergrivier', province: 'WC', category: 'B', miif_category: 'B3', peer_group_id: 'B3-a', peer_group_label: 'B3 small-town (mock)', population_2022: 1000, households_2022: 300, area_km2: 100, density_per_km2: 10, growth_rate: 1.0, flag_count: 1, data_completeness: 0.9 },
  { code: 'WC012', name: 'Cederberg', province: 'WC', category: 'B', miif_category: 'B3', peer_group_id: 'B3-a', peer_group_label: 'B3 small-town (mock)', population_2022: 900, households_2022: null, area_km2: 120, density_per_km2: 7.5, growth_rate: null, flag_count: 0, data_completeness: 0.5 },
];
const ratioDefs = [
  { ratio_id: 'employee_cost_pct_opex', label: 'Employee costs as % of operating expenditure', unit: '%', family: 'staffing_proxy', norm_low: 25, norm_high: 40, norm_source: 'MFMA Circular 71 (mock)', provisional: false },
  { ratio_id: 'opex_per_capita', label: 'Operating expenditure per capita', unit: 'R', family: 'spend', provisional: true },
  { ratio_id: 'creditor_days', label: 'Creditor days', unit: 'days', family: 'financial_health', norm_low: null, norm_high: 30, norm_source: 'MFMA Circular 71 (mock)', provisional: false },
];
const peerStats = { n: 8, p25: 30, median: 35, p75: 42, min: 20, max: 60 };
function ratios(code) {
  return [
    { ratio_id: 'employee_cost_pct_opex', label: ratioDefs[0].label, unit: '%', family: 'staffing_proxy', value: 44, status: 'ok', peer: peerStats, peer_position: 78, robust_z: 1.1, norm_low: 25, norm_high: 40, norm_source: 'MFMA Circular 71 (mock)', norm_gap: 4, provisional: false },
    { ratio_id: 'opex_per_capita', label: ratioDefs[1].label, unit: 'R', family: 'spend', value: code === 'WC013' ? 12345 : null, status: code === 'WC013' ? 'ok' : 'missing_input', peer: { n: 8, p25: 9000, median: 11000, p75: 14000, min: 7000, max: 20000 }, peer_position: 60, robust_z: 0.4, provisional: true },
    { ratio_id: 'creditor_days', label: ratioDefs[2].label, unit: 'days', family: 'financial_health', value: 95, status: 'ok', peer: { n: 8, p25: 20, median: 35, p75: 60, min: 5, max: 100 }, peer_position: 96, robust_z: 2.4, norm_low: null, norm_high: 30, norm_source: 'MFMA Circular 71 (mock)', norm_gap: 65, provisional: false },
  ];
}
const flags = (code) => [{ code, name: munis.find((m) => m.code === code)?.name, province: 'WC', peer_group_label: 'B3 small-town (mock)', ratio_id: 'creditor_days', ratio_label: 'Creditor days', flag_type: 'outside_treasury_norm', value: 95, peer_median: 35, severity: 65, message: 'Mock flag', provisional: false }];

export const health = () => delay({ status: 'ok', db_built_at: null, data_year: 2025, municipality_count: 2, active_count: 2 });
export const meta = () => delay({
  data_year: 2025, years_available: [2025], ratio_defs: ratioDefs,
  peer_groups: [{ peer_group_id: 'B3-a', label: 'B3 small-town (mock)', description: 'Mock', member_count: 2 }],
  provisional_notice: 'MOCK: placeholder notice.',
  provenance: [{ dataset: 'mock', source_name: 'Mock', publisher: 'n/a', url: 'https://example.org', retrieved_at: null, source_last_updated: null, method: 'mock', caveats: 'Not real data.' }],
});
export const municipalities = () => delay(munis);
export const municipality = (code) => {
  const m = munis.find((x) => x.code.toLowerCase() === String(code).toLowerCase());
  if (!m) return Promise.reject(Object.assign(new Error('404: Unknown municipality'), { status: 404 }));
  return delay({
    entity: { demarcation_code: m.code, name: m.name, province_code: m.province, category: m.category, miif_category: m.miif_category, population_2022: m.population_2022, households_2022: m.households_2022, area_km2: m.area_km2, density_per_km2: m.density_per_km2, growth_rate_2011_2022: m.growth_rate, peer_group_id: m.peer_group_id, peer_group_label: m.peer_group_label, peer_basis: 'Mock peer basis.' },
    ratios: ratios(m.code), flags: m.code === 'WC013' ? flags(m.code) : [],
    audit_opinions: [{ financial_year_end: 2025, opinion_code: 'X', opinion_label: 'Mock opinion' }],
    missing: m.code === 'WC013' ? [] : [{ dataset: 'census', field: 'households_2022', issue: 'missing', detail: 'mock' }],
    peers: munis.filter((x) => x.code !== m.code).map((x) => ({ code: x.code, name: x.name, population_2022: x.population_2022, area_km2: x.area_km2 })),
  });
};
export const peerGroups = () => delay([{ peer_group_id: 'B3-a', label: 'B3 small-town (mock)', description: 'Mock', member_count: 2, rule: 'mock' }]);
export const peerGroup = () => delay({ group: { peer_group_id: 'B3-a', label: 'B3 small-town (mock)', description: 'Mock', member_count: 2, rule: 'mock rule' }, members: munis, stats: ratioDefs.map((d) => ({ ratio_id: d.ratio_id, label: d.label, unit: d.unit, ...peerStats })) });
export const flagsList = () => delay(flags('WC013'));
export { flagsList as flags };
export const missingData = () => delay([{ demarcation_code: 'WC012', name: 'Cederberg', dataset: 'census', field: 'households_2022', issue: 'missing', detail: 'mock' }]);
export const distribution = () => delay([]);
