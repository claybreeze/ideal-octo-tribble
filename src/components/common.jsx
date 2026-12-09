import React, { useEffect, useState, useMemo } from 'react';

export function useAsync(fn, deps) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  useEffect(() => {
    let alive = true;
    setState((s) => ({ data: s.data, error: null, loading: true }));
    Promise.resolve()
      .then(fn)
      .then((data) => alive && setState({ data, error: null, loading: false }))
      .catch((error) => alive && setState({ data: null, error, loading: false }));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return state;
}

export const Loading = ({ what = 'data' }) => (
  <div className="state state-loading" role="status" aria-live="polite">
    <span className="spinner" aria-hidden="true" /> Loading {what}…
  </div>
);

export const ErrorBox = ({ error, what = 'data' }) => (
  <div className="state state-error" role="alert">
    <strong>Could not load {what}.</strong>{' '}
    <span>{error?.message || String(error)}</span>
    <div className="muted small">Check that the API is running (python run.py --dev) and reload.</div>
  </div>
);

export const Badge = ({ kind = 'neutral', children, title }) => (
  <span className={`badge badge-${kind}`} title={title}>{children}</span>
);

export const Provisional = ({ title = 'Threshold or method not drawn from a statute/circular; treat as indicative.' }) => (
  <Badge kind="warn" title={title}>Provisional</Badge>
);

export const NoData = ({ children = 'No data' }) => <span className="nodata">{children}</span>;

export function Async({ state, what, children }) {
  if (state.loading && !state.data) return <Loading what={what} />;
  if (state.error) return <ErrorBox error={state.error} what={what} />;
  if (!state.data) return null;
  return children(state.data);
}

// Generic sortable table. columns: {key,label,render?,value?,numeric?}
export function SortTable({ columns, rows, initialSort, onRowClick, rowKey, caption, empty = 'No rows match.' }) {
  const [sort, setSort] = useState(initialSort || { key: null, dir: 'asc' });
  const sorted = useMemo(() => {
    if (!sort.key) return rows;
    const col = columns.find((c) => c.key === sort.key);
    const get = (r) => (col.value ? col.value(r) : r[col.key]);
    const out = [...rows];
    out.sort((a, b) => {
      const x = get(a), y = get(b);
      const xn = x === null || x === undefined || x === '' || (typeof x === 'number' && !Number.isFinite(x));
      const yn = y === null || y === undefined || y === '' || (typeof y === 'number' && !Number.isFinite(y));
      if (xn && yn) return 0;
      if (xn) return 1; // missing always last
      if (yn) return -1;
      const c = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true });
      return sort.dir === 'asc' ? c : -c;
    });
    return out;
  }, [rows, sort, columns]);

  const toggle = (key) => setSort((s) => (s.key === key ? { key, dir: s.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: 'asc' }));

  return (
    <div className="table-wrap">
      <table className="data-table">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead>
          <tr>
            {columns.map((c) => (
              <th
                key={c.key}
                scope="col"
                className={c.numeric ? 'num' : ''}
                aria-sort={sort.key === c.key ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none'}
              >
                <button type="button" className="th-btn" onClick={() => toggle(c.key)}>
                  {c.label}
                  <span aria-hidden="true" className="sort-ind">{sort.key === c.key ? (sort.dir === 'asc' ? ' ▲' : ' ▼') : ''}</span>
                </button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.length === 0 && (
            <tr><td colSpan={columns.length} className="muted">{empty}</td></tr>
          )}
          {sorted.map((r, i) => (
            <tr
              key={rowKey ? rowKey(r, i) : i}
              className={onRowClick ? 'clickable' : ''}
              onClick={onRowClick ? () => onRowClick(r) : undefined}
            >
              {columns.map((c) => (
                <td key={c.key} className={c.numeric ? 'num' : ''}>
                  {c.render ? c.render(r) : (r[c.key] ?? <NoData />)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function navigate(hash) {
  window.location.hash = hash;
}
