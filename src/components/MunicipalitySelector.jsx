import React, { useMemo, useState, useRef, useEffect } from 'react';

// Type-ahead selector with province / MIIF / peer-group filters.
export default function MunicipalitySelector({ municipalities, meta, current, onSelect }) {
  const [q, setQ] = useState('');
  const [province, setProvince] = useState('');
  const [miif, setMiif] = useState('');
  const [peer, setPeer] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const boxRef = useRef(null);

  const provinces = useMemo(() => [...new Set(municipalities.map((m) => m.province).filter(Boolean))].sort(), [municipalities]);
  const miifs = useMemo(() => [...new Set(municipalities.map((m) => m.miif_category).filter(Boolean))].sort(), [municipalities]);
  const peers = meta?.peer_groups || [];

  const matches = useMemo(() => {
    const t = q.trim().toLowerCase();
    return municipalities
      .filter((m) => (!province || m.province === province) && (!miif || m.miif_category === miif) && (!peer || m.peer_group_id === peer))
      .filter((m) => !t || m.name?.toLowerCase().includes(t) || m.code?.toLowerCase().includes(t))
      .slice(0, 50);
  }, [municipalities, q, province, miif, peer]);

  useEffect(() => setActive(0), [q, province, miif, peer]);
  useEffect(() => {
    const h = (e) => { if (boxRef.current && !boxRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', h);
    return () => document.removeEventListener('mousedown', h);
  }, []);

  const choose = (m) => { onSelect(m.code); setQ(''); setOpen(false); };
  const onKey = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setActive((a) => Math.min(a + 1, matches.length - 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
    else if (e.key === 'Enter' && open && matches[active]) { e.preventDefault(); choose(matches[active]); }
    else if (e.key === 'Escape') setOpen(false);
  };

  return (
    <div className="selector" ref={boxRef}>
      <div className="selector-search">
        <label htmlFor="muni-q">Municipality</label>
        <input
          id="muni-q" type="text" role="combobox" aria-expanded={open} aria-controls="muni-list" aria-autocomplete="list"
          aria-activedescendant={open && matches[active] ? `muni-opt-${matches[active].code}` : undefined}
          placeholder={current ? `Current: ${current} — type a name or code` : 'Type a name or code'}
          value={q} autoComplete="off"
          onChange={(e) => { setQ(e.target.value); setOpen(true); }}
          onFocus={() => setOpen(true)} onKeyDown={onKey}
        />
        {open && (
          <ul id="muni-list" role="listbox" className="selector-list">
            {matches.length === 0 && <li className="muted" role="option" aria-selected="false">No municipalities match.</li>}
            {matches.map((m, i) => (
              <li key={m.code} id={`muni-opt-${m.code}`} role="option" aria-selected={i === active}
                  className={i === active ? 'active' : ''} onMouseDown={() => choose(m)} onMouseEnter={() => setActive(i)}>
                <span>{m.name}</span> <span className="muted small">{m.code} · {m.miif_category || '—'} · {m.province || '—'}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="selector-filter">
        <label htmlFor="f-prov">Province</label>
        <select id="f-prov" value={province} onChange={(e) => setProvince(e.target.value)}>
          <option value="">All</option>{provinces.map((p) => <option key={p}>{p}</option>)}
        </select>
      </div>
      <div className="selector-filter">
        <label htmlFor="f-miif">MIIF category</label>
        <select id="f-miif" value={miif} onChange={(e) => setMiif(e.target.value)}>
          <option value="">All</option>{miifs.map((p) => <option key={p}>{p}</option>)}
        </select>
      </div>
      <div className="selector-filter">
        <label htmlFor="f-peer">Peer group</label>
        <select id="f-peer" value={peer} onChange={(e) => setPeer(e.target.value)}>
          <option value="">All</option>{peers.map((p) => <option key={p.peer_group_id} value={p.peer_group_id}>{p.label}</option>)}
        </select>
      </div>
    </div>
  );
}
