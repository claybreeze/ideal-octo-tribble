import React, { useState, useMemo } from 'react';
import { api } from '../web/api.js';
import { useAsync, Async, SortTable, NoData } from './common.jsx';
import { fmtDate } from './format.js';

function MissingLog() {
  const state = useAsync(() => api.missingData(), []);
  const [text, setText] = useState('');
  const [dataset, setDataset] = useState('');
  return (
    <Async state={state} what="missing-data log">
      {(rows) => {
        const datasets = [...new Set(rows.map((r) => r.dataset).filter(Boolean))].sort();
        const t = text.trim().toLowerCase();
        const shown = rows.filter((r) => (!dataset || r.dataset === dataset) && (!t || `${r.demarcation_code} ${r.name} ${r.field} ${r.issue} ${r.detail}`.toLowerCase().includes(t)));
        return (
          <>
            <div className="filters">
              <div><label htmlFor="ml-text">Search</label><input id="ml-text" type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Municipality, field, issue…" /></div>
              <div><label htmlFor="ml-ds">Dataset</label>
                <select id="ml-ds" value={dataset} onChange={(e) => setDataset(e.target.value)}>
                  <option value="">All</option>{datasets.map((d) => <option key={d}>{d}</option>)}
                </select></div>
            </div>
            <p className="muted small" role="status">{shown.length} of {rows.length} entries</p>
            <SortTable
              caption="Missing-data log" rows={shown} rowKey={(r, i) => i}
              initialSort={{ key: 'name', dir: 'asc' }}
              columns={[
                { key: 'name', label: 'Municipality', render: (r) => (r.demarcation_code ? <a href={`#/profile/${r.demarcation_code}`}>{r.name || r.demarcation_code}</a> : r.name) },
                { key: 'demarcation_code', label: 'Code' },
                { key: 'dataset', label: 'Dataset' },
                { key: 'field', label: 'Field' },
                { key: 'issue', label: 'Issue' },
                { key: 'detail', label: 'Detail', render: (r) => r.detail || <span className="muted">—</span> },
              ]}
            />
          </>
        );
      }}
    </Async>
  );
}

export default function Methodology({ meta }) {
  const prov = meta?.provenance || [];
  return (
    <div>
      <section className="panel">
        <h2>Data &amp; methodology</h2>
        <div className="notice" role="note">
          <strong>Provisional.</strong> {meta?.provisional_notice || 'Thresholds not taken from a statute or Treasury circular, and the peer-outlier cut-off, are provisional and flagged as such throughout.'}
        </div>
        <p><strong>Employee cost is a staffing proxy.</strong> No public headcount, organogram or vacancy data exists, so employee-related cost is used as a proxy for staffing. Read staffing ratios as cost indicators, not as measures of establishment size.</p>
        <p className="muted">Phase 0 uses public data only. Missing inputs are shown as “No data” and are excluded from peer statistics — never scored as zero or as a pass.</p>
        {meta?.data_year && <p className="muted small">Data year: {meta.data_year}{meta.years_available?.length ? ` · years available: ${meta.years_available.join(', ')}` : ''}</p>}
      </section>
      <section className="panel">
        <h3>Data provenance</h3>
        <SortTable
          caption="Data provenance" rows={prov} rowKey={(r, i) => `${r.dataset}-${i}`}
          columns={[
            { key: 'dataset', label: 'Dataset' },
            { key: 'source_name', label: 'Source' },
            { key: 'publisher', label: 'Publisher' },
            { key: 'url', label: 'URL', render: (r) => (r.url ? <a href={r.url} target="_blank" rel="noopener noreferrer" className="break">{r.url}</a> : <NoData>—</NoData>) },
            { key: 'retrieved_at', label: 'Retrieved', render: (r) => fmtDate(r.retrieved_at) },
            { key: 'source_last_updated', label: 'Last updated', render: (r) => fmtDate(r.source_last_updated) },
            { key: 'method', label: 'Method' },
            { key: 'caveats', label: 'Caveats', render: (r) => r.caveats || r.licence_note || '—' },
          ]}
        />
      </section>
      <section className="panel">
        <h3>Missing-data log</h3>
        <MissingLog />
      </section>
    </div>
  );
}
