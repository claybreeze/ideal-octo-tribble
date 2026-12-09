import React, { useEffect, useState } from 'react';
import { api, MOCK } from '../web/api.js';
import { useAsync, Loading, ErrorBox } from './common.jsx';
import Profile from './Profile.jsx';
import PeerGroup from './PeerGroup.jsx';
import Flags from './Flags.jsx';
import Methodology from './Methodology.jsx';

class Boundary extends React.Component {
  state = { err: null };
  static getDerivedStateFromError(err) { return { err }; }
  componentDidUpdate(prev) { if (prev.k !== this.props.k && this.state.err) this.setState({ err: null }); }
  render() { return this.state.err ? <ErrorBox error={this.state.err} what="this view" /> : this.props.children; }
}

const DEFAULT_CODE = 'WC013';

function useRoute() {
  const parse = () => {
    const parts = window.location.hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent);
    return { view: parts[0] || 'profile', arg: parts[1] };
  };
  const [route, setRoute] = useState(parse);
  useEffect(() => {
    const h = () => { setRoute(parse()); window.scrollTo(0, 0); };
    window.addEventListener('hashchange', h);
    return () => window.removeEventListener('hashchange', h);
  }, []);
  return route;
}

const NAV = [
  ['profile', 'Municipality profile'],
  ['peers', 'Peer groups'],
  ['flags', 'National flags'],
  ['data', 'Data & methodology'],
];

export default function App() {
  const route = useRoute();
  const meta = useAsync(() => api.meta(), []);
  const munis = useAsync(() => api.municipalities(), []);

  useEffect(() => {
    const t = { profile: 'Profile', peers: 'Peer groups', flags: 'National flags', data: 'Data & methodology' }[route.view] || '';
    document.title = `${t} — Municipal Benchmark Model (Phase 0)`;
  }, [route.view]);

  let body;
  if ((meta.loading || munis.loading) && !(meta.data && munis.data)) body = <Loading what="benchmark data" />;
  else if (meta.error || munis.error) body = <ErrorBox error={meta.error || munis.error} what="benchmark data" />;
  else {
    const m = meta.data, list = munis.data;
    switch (route.view) {
      case 'peers': body = <PeerGroup id={route.arg} meta={m} />; break;
      case 'flags': body = <Flags meta={m} municipalities={list} />; break;
      case 'data': body = <Methodology meta={m} />; break;
      default: body = <Profile code={route.arg || DEFAULT_CODE} meta={m} municipalities={list} />;
    }
  }

  return (
    <>
      <a href="#main" className="skip" onClick={(e) => { e.preventDefault(); document.getElementById('main')?.focus(); }}>Skip to content</a>
      {MOCK && <div className="mock-banner" role="alert">MOCK DATA — placeholder values for UI development only. Not real municipal data.</div>}
      <header className="app-header">
        <div className="wrap">
          <h1>Municipal Benchmark Model <span className="sub">— Phase 0 prototype (public data only)</span></h1>
          <nav aria-label="Views">
            {NAV.map(([k, label]) => (
              <a key={k} href={`#/${k}${k === 'peers' && route.view === 'profile' ? '' : ''}`}
                 aria-current={route.view === k || (k === 'profile' && !NAV.some(([x]) => x === route.view)) ? 'page' : undefined}>{label}</a>
            ))}
          </nav>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="wrap"><Boundary k={route.view + route.arg}>{body}</Boundary></main>
      <footer className="wrap app-footer">
        Mubesko Africa · Phase 0 prototype. Public data only; staffing figures are cost proxies; provisional thresholds are marked.
      </footer>
    </>
  );
}
