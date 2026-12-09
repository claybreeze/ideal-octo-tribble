import React, { useState } from 'react';
import { api } from '../web/api.js';
import { useAsync, Async, SortTable, Provisional, Badge, NoData, navigate } from './common.jsx';
import { fmtNumber, fmtValue, isNum, FLAG_LABEL } from './format.js';

export default function Flags({ meta, municipalities }) {
  const [f, setF] = useState({ flag_type: '', ratio_id: '', province: '', peer_group: '', min_severity: '' });
  const set = (k) => (e) => setF((s) => ({ ...s, [k]: e.target.value }));
  const state = useAsync(() => api.flags({ ...f, limit: 0 }), [f.flag_type, f.ratio_id, f.province, f.peer_group, f.min_severity]);
  const provinces = [...new Set(municipalities.map((m) => m.province).filter(Boolean))].sort();
  const ratioDefs = meta?.ratio_defs || [];
  const unitOf = (id) => ratioDefs.find((r) => r.ratio_id === id)?.unit;

  return (
    <div>
      <section className="panel">
        <h2>National flags</h2>
        <p className="muted">Peer-outlier and Treasury-norm flags across all municipalities. Outlier threshold (|robust z| ≥ 2.0) is provisional. Audit red flags (adverse/disclaimer opinions) are listed first; severity is in each ratio's own unit, so compare severities within a ratio. Click a row to open the profile.</p>
        <div className="filters">
          <div><label htmlFor="ff-type">Flag type</label>
            <select id="ff-type" value={f.flag_type} onChange={set('flag_type')}>
              <option value="">All</option>{Object.entries(FLAG_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select></div>
          <div><label htmlFor="ff-ratio">Ratio</label>
            <select id="ff-ratio" value={f.ratio_id} onChange={set('ratio_id')}>
              <option value="">All</option>{ratioDefs.map((r) => <option key={r.ratio_id} value={r.ratio_id}>{r.label}</option>)}
            </select></div>
          <div><label htmlFor="ff-prov">Province</label>
            <select id="ff-prov" value={f.province} onChange={set('province')}>
              <option value="">All</option>{provinces.map((p) => <option key={p}>{p}</option>)}
            </select></div>
          <div><label htmlFor="ff-pg">Peer group</label>
            <select id="ff-pg" value={f.peer_group} onChange={set('peer_group')}>
              <option value="">All</option>{(meta?.peer_groups || []).map((g) => <option key={g.peer_group_id} value={g.peer_group_id}>{g.label}</option>)}
            </select></div>
          <div><label htmlFor="ff-sev">Min severity</label>
            <select id="ff-sev" value={f.min_severity} onChange={set('min_severity')}>
              <option value="">Any</option>{[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}+</option>)}
            </select></div>
        </div>
      </section>
      <Async state={state} what="flags">
        {(rows) => (
          <section className="panel">
            <p className="muted small" role="status">{rows.length} flag{rows.length === 1 ? '' : 's'}</p>
            <SortTable
              caption="National flags" rows={rows} rowKey={(r) => `${r.code}-${r.ratio_id}-${r.flag_type}`}
              onRowClick={(r) => navigate(`#/profile/${r.code}`)}
              columns={[
                { key: 'name', label: 'Municipality', render: (r) => <a href={`#/profile/${r.code}`} onClick={(e) => e.stopPropagation()}>{r.name}</a> },
                { key: 'province', label: 'Province', render: (r) => r.province || <NoData /> },
                { key: 'peer_group_label', label: 'Peer group', render: (r) => r.peer_group_label || <NoData /> },
                { key: 'ratio_label', label: 'Ratio', render: (r) => r.ratio_label || r.ratio_id },
                { key: 'flag_type', label: 'Flag', render: (r) => <><Badge kind={r.flag_type === 'red_flag' ? 'bad' : 'warn'}>{FLAG_LABEL[r.flag_type] || r.flag_type}</Badge>{r.provisional && <> <Provisional /></>}</> },
                { key: 'value', label: 'Value', numeric: true, render: (r) => (isNum(r.value) ? fmtValue(r.value, unitOf(r.ratio_id)) : <NoData />) },
                { key: 'peer_median', label: 'Peer median', numeric: true, render: (r) => (isNum(r.peer_median) ? fmtValue(r.peer_median, unitOf(r.ratio_id)) : <NoData />) },
                { key: 'severity', label: 'Severity', numeric: true, render: (r) => fmtNumber(r.severity, 2) },
                { key: 'message', label: 'Detail' },
              ]}
            />
          </section>
        )}
      </Async>
    </div>
  );
}
