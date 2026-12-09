import React, { useMemo } from 'react';
import { api } from '../web/api.js';
import { useAsync, Async, Provisional, Badge, NoData, navigate } from './common.jsx';
import MunicipalitySelector from './MunicipalitySelector.jsx';
import RangeBar, { RangeLegend } from './RangeBar.jsx';
import { fmtNumber, fmtValue, fmtPct, isNum, ordinal, FAMILY_ORDER, FAMILY_LABEL, FLAG_LABEL, normText, NO_DATA, unitKind } from './format.js';

const Stat = ({ label, children }) => (
  <div className="stat"><dt>{label}</dt><dd>{children}</dd></div>
);

function Header({ e, ratioCount }) {
  const pick = (...keys) => keys.map((k) => e[k]).find((v) => v !== undefined && v !== null && v !== '');
  const code = pick('demarcation_code', 'code');
  const pop = pick('population_2022'), hh = pick('households_2022'), area = pick('area_km2'),
    dens = pick('density_per_km2'), gr = pick('growth_rate_2011_2022', 'growth_rate');
  const dash = (v, f) => (isNum(v) ? f(v) : <NoData />);
  return (
    <section className="panel profile-head" aria-labelledby="muni-title">
      <div className="head-top">
        <h2 id="muni-title">{e.name} <span className="code">{code}</span></h2>
        <div className="chips">
          {e.miif_category && <Badge kind="info" title="Municipal Infrastructure Investment Framework category">MIIF {e.miif_category}</Badge>}
          {e.province_code && <Badge>{e.province_code}</Badge>}
          {e.status && e.status !== 'active' && <Badge kind="warn">{e.status}</Badge>}
        </div>
      </div>
      <dl className="stats">
        <Stat label="Population (2022)">{dash(pop, (v) => fmtNumber(v))}</Stat>
        <Stat label="Households (2022)">{dash(hh, (v) => fmtNumber(v))}{isNum(hh) && <span className="muted small"> derived</span>}</Stat>
        <Stat label="Area">{dash(area, (v) => fmtValue(v, 'km2'))}</Stat>
        <Stat label="Density">{dash(dens, (v) => `${fmtNumber(v, v < 10 ? 1 : 0)} /km²`)}</Stat>
        <Stat label="Growth (2011–22)">{dash(gr, (v) => `${fmtNumber(v, 2)}% p.a.`)}</Stat>
      </dl>
      <div className="peer-basis">
        <strong>Peer group:</strong> {e.peer_group_label || <NoData>Not assigned</NoData>}
        {e.peer_basis && <p className="muted"><em>Why these peers:</em> {e.peer_basis}</p>}
      </div>
    </section>
  );
}

function NormCell({ r }) {
  const t = normText(r);
  if (!t) return <span className="muted">—</span>;
  const outside = isNum(r.norm_gap) && r.norm_gap > 0;
  return (
    <div>
      <span className={outside ? 'norm-out' : ''}>{t}</span>
      {isNum(r.norm_gap) && <div className="small">{outside ? `Outside norm by ${unitKind(r.unit) === 'pct' ? `${fmtNumber(r.norm_gap, 1)} percentage points` : fmtValue(r.norm_gap, r.unit)}` : 'Within norm'}</div>}
      {r.norm_source && <div className="muted small">{r.norm_source}</div>}
    </div>
  );
}

function RatioTable({ ratios }) {
  const groups = useMemo(() => {
    const m = {};
    ratios.forEach((r) => { (m[r.family || 'other'] ||= []).push(r); });
    const order = [...FAMILY_ORDER, ...Object.keys(m).filter((k) => !FAMILY_ORDER.includes(k))];
    return order.filter((k) => m[k]).map((k) => [k, m[k]]);
  }, [ratios]);
  return (
    <section className="panel" aria-labelledby="ratios-h">
      <h3 id="ratios-h">Ratios vs peers</h3>
      <RangeLegend />
      {groups.map(([fam, rows]) => (
        <div key={fam} className="family">
          <h4>{FAMILY_LABEL[fam] || fam}</h4>
          <div className="table-wrap">
            <table className="data-table ratio-table">
              <caption className="sr-only">{FAMILY_LABEL[fam] || fam} ratios</caption>
              <thead>
                <tr>
                  <th scope="col">Ratio</th><th scope="col" className="num">Value</th><th scope="col">Position vs peers</th>
                  <th scope="col" className="num">Peer percentile</th><th scope="col" className="num" title="Robust z-score: (value − median) / (IQR/1.349)">Robust z</th><th scope="col">Treasury norm</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const missing = !isNum(r.value) || (r.status && r.status !== 'ok');
                  const why = { missing_input: 'No data (input missing)', zero_denominator: 'No data (zero denominator)' }[r.status] || NO_DATA;
                  return (
                    <tr key={r.ratio_id}>
                      <th scope="row" className="ratio-name">
                        {r.label || r.ratio_id} {r.provisional && <Provisional />}
                      </th>
                      <td className="num strong">{missing ? <NoData>{why}</NoData> : fmtValue(r.value, r.unit)}</td>
                      <td>{missing && !r.peer ? <span className="muted small">—</span> : <RangeBar ratio={r} />}
                        {r.peer && isNum(r.peer.median) && <div className="muted small">Peer median {fmtValue(r.peer.median, r.unit)} (n={r.peer.n ?? '?'})</div>}</td>
                      <td className="num">{missing || !isNum(r.peer_position) ? <NoData>—</NoData> : ordinal(r.peer_position)}</td>
                      <td className={`num ${isNum(r.robust_z) && Math.abs(r.robust_z) >= 2 ? 'z-out' : ''}`}>{missing || !isNum(r.robust_z) ? <NoData>—</NoData> : fmtNumber(r.robust_z, 2)}</td>
                      <td><NormCell r={r} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </section>
  );
}

function Flags({ flags, ratios }) {
  const label = (id) => ratios.find((r) => r.ratio_id === id)?.label || id;
  return (
    <section className="panel" aria-labelledby="flags-h">
      <h3 id="flags-h">Flags ({flags.length})</h3>
      {flags.length === 0 ? <p className="muted">No flags raised for this municipality.</p> : (
        <ul className="flag-list">
          {[...flags].sort((a, b) => (b.severity ?? 0) - (a.severity ?? 0)).map((f, i) => (
            <li key={i}>
              <Badge kind={f.flag_type === 'red_flag' ? 'bad' : 'warn'}>{FLAG_LABEL[f.flag_type] || f.flag_type}</Badge>{' '}
              <strong>{f.ratio_label || label(f.ratio_id)}</strong>{' '}
              <span className="muted small">severity {fmtNumber(f.severity, 2)}</span>{f.provisional && <> <Provisional /></>}
              <div>{f.message}</div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Audit({ rows }) {
  return (
    <section className="panel" aria-labelledby="audit-h">
      <h3 id="audit-h">Audit opinions</h3>
      {rows.length === 0 ? <p><NoData>No audit opinion data</NoData></p> : (
        <table className="data-table compact">
          <thead><tr><th scope="col">Financial year end</th><th scope="col">Opinion</th></tr></thead>
          <tbody>
            {[...rows].sort((a, b) => (b.financial_year_end ?? 0) - (a.financial_year_end ?? 0)).map((r, i) => (
              <tr key={i}><td>{r.financial_year_end ?? r.year}</td><td>{r.opinion_label || r.opinion_code || <NoData />}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function Peers({ peers }) {
  return (
    <section className="panel" aria-labelledby="peers-h">
      <h3 id="peers-h">Peers ({peers.length})</h3>
      {peers.length === 0 ? <p className="muted">No peers listed.</p> : (
        <ul className="peer-list">
          {peers.map((p) => (
            <li key={p.code}>
              <a href={`#/profile/${p.code}`}>{p.name}</a>{' '}
              <span className="muted small">{p.code} · pop {isNum(p.population_2022) ? fmtNumber(p.population_2022) : NO_DATA} · {isNum(p.area_km2) ? fmtValue(p.area_km2, 'km2') : NO_DATA}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Missing({ rows }) {
  if (!rows.length) return null;
  return (
    <section className="panel" aria-labelledby="miss-h">
      <h3 id="miss-h">Missing data for this municipality ({rows.length})</h3>
      <ul className="plain">
        {rows.map((m, i) => <li key={i}><code>{m.dataset}.{m.field}</code>: {m.issue}{m.detail ? <span className="muted"> — {m.detail}</span> : null}</li>)}
      </ul>
    </section>
  );
}

export default function Profile({ code, meta, municipalities }) {
  const state = useAsync(() => api.municipality(code), [code]);
  return (
    <div>
      <MunicipalitySelector municipalities={municipalities} meta={meta} current={code} onSelect={(c) => navigate(`#/profile/${c}`)} />
      <Async state={state} what={`profile for ${code}`}>
        {(d) => {
          const ratios = d.ratios || [];
          const provCount = ratios.filter((r) => r.provisional).length;
          return (
            <>
              <Header e={d.entity || {}} />
              {d.entity?.peer_group_id && (
                <p className="small"><a href={`#/peers/${d.entity.peer_group_id}`}>View full peer group and statistics →</a></p>
              )}
              {provCount > 0 && <p className="notice">{provCount} of the ratios below {provCount > 1 ? "use" : "uses"} provisional thresholds or methods (marked “Provisional”). See Data &amp; methodology.</p>}
              <RatioTable ratios={ratios} />
              <div className="two-col">
                <Flags flags={d.flags || []} ratios={ratios} />
                <Audit rows={d.audit_opinions || []} />
              </div>
              <Peers peers={d.peers || []} />
              <Missing rows={d.missing || []} />
            </>
          );
        }}
      </Async>
    </div>
  );
}
