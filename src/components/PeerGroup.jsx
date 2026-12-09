import React from 'react';
import { api } from '../web/api.js';
import { useAsync, Async, SortTable, NoData, navigate } from './common.jsx';
import { fmtNumber, fmtValue, isNum } from './format.js';

export default function PeerGroup({ id, meta }) {
  const groups = meta?.peer_groups || [];
  const state = useAsync(() => (id ? api.peerGroup(id) : Promise.resolve(null)), [id]);
  const numCell = (v, f = (x) => fmtNumber(x)) => (isNum(v) ? f(v) : <NoData />);
  return (
    <div>
      <section className="panel">
        <label htmlFor="pg-select" className="block-label">Peer group</label>
        <select id="pg-select" value={id || ''} onChange={(e) => navigate(`#/peers/${e.target.value}`)}>
          <option value="">Select a peer group…</option>
          {groups.map((g) => <option key={g.peer_group_id} value={g.peer_group_id}>{g.label} ({g.member_count})</option>)}
        </select>
      </section>
      {!id && <p className="muted">Choose a peer group to see its members and per-ratio statistics.</p>}
      {id && (
        <Async state={state} what="peer group">
          {(d) => d && (
            <>
              <section className="panel">
                <h2>{d.group.label}</h2>
                <p>{d.group.description}</p>
                {d.group.rule && <p className="muted"><em>Rule:</em> {d.group.rule}</p>}
                <p className="muted small">{d.group.member_count} members</p>
              </section>
              <section className="panel">
                <h3>Members</h3>
                <SortTable
                  caption="Peer group members" rows={d.members || []} rowKey={(r) => r.code} onRowClick={(r) => navigate(`#/profile/${r.code}`)}
                  initialSort={{ key: 'name', dir: 'asc' }}
                  columns={[
                    { key: 'name', label: 'Municipality', render: (r) => <a href={`#/profile/${r.code}`} onClick={(e) => e.stopPropagation()}>{r.name}</a> },
                    { key: 'code', label: 'Code' },
                    { key: 'province', label: 'Province', render: (r) => r.province || r.province_code || <NoData /> },
                    { key: 'population_2022', label: 'Population 2022', numeric: true, render: (r) => numCell(r.population_2022) },
                    { key: 'households_2022', label: 'Households', numeric: true, render: (r) => numCell(r.households_2022) },
                    { key: 'area_km2', label: 'Area (km²)', numeric: true, render: (r) => numCell(r.area_km2, (v) => fmtNumber(v, v < 100 ? 1 : 0)) },
                    { key: 'density_per_km2', label: 'Density /km²', numeric: true, render: (r) => numCell(r.density_per_km2, (v) => fmtNumber(v, v < 10 ? 1 : 0)) },
                    { key: 'growth_rate', label: 'Growth % p.a.', numeric: true, render: (r) => numCell(r.growth_rate ?? r.growth_rate_2011_2022, (v) => fmtNumber(v, 2)), value: (r) => r.growth_rate ?? r.growth_rate_2011_2022 },
                    { key: 'flag_count', label: 'Flags', numeric: true, render: (r) => numCell(r.flag_count) },
                  ]}
                />
              </section>
              <section className="panel">
                <h3>Peer statistics by ratio</h3>
                <SortTable
                  caption="Peer group statistics by ratio" rows={d.stats || []} rowKey={(r) => r.ratio_id}
                  columns={[
                    { key: 'label', label: 'Ratio', render: (r) => r.label || r.ratio_id },
                    { key: 'n', label: 'n', numeric: true, render: (r) => numCell(r.n) },
                    ...['min', 'p25', 'median', 'p75', 'max'].map((k) => ({
                      key: k, label: { min: 'Min', p25: 'p25', median: 'Median', p75: 'p75', max: 'Max' }[k], numeric: true,
                      render: (r) => (isNum(r[k]) ? fmtValue(r[k], r.unit) : <NoData />),
                    })),
                  ]}
                />
              </section>
            </>
          )}
        </Async>
      )}
    </div>
  );
}
