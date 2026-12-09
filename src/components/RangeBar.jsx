import React from 'react';
import { isNum, fmtValue, normText } from './format.js';

const W = 260, H = 30, PAD = 6;

// Plain-SVG range bar: peer min-max whisker, p25-p75 box, median tick,
// Treasury norm band (shaded) and the municipality's own marker.
export default function RangeBar({ ratio }) {
  const { peer, value, norm_low, norm_high, unit } = ratio;
  const hasPeer = peer && isNum(peer.min) && isNum(peer.max);
  const hasVal = isNum(value);
  if (!hasPeer && !hasVal) return <span className="muted small">No peer range</span>;

  const pts = [value, norm_low, norm_high, peer?.min, peer?.max, peer?.p25, peer?.p75].filter(isNum);
  let lo = Math.min(...pts), hi = Math.max(...pts);
  if (lo === hi) { lo -= 1; hi += 1; }
  const span = hi - lo;
  lo -= span * 0.04; hi += span * 0.04;
  const x = (v) => PAD + ((v - lo) / (hi - lo)) * (W - 2 * PAD);
  const mid = H / 2;

  const hasLo = isNum(norm_low), hasHi = isNum(norm_high);
  const normX1 = hasLo ? x(norm_low) : PAD;
  const normX2 = hasHi ? x(norm_high) : W - PAD;

  const desc = [
    hasPeer ? `Peer range ${fmtValue(peer.min, unit)} to ${fmtValue(peer.max, unit)}, middle half ${fmtValue(peer.p25, unit)} to ${fmtValue(peer.p75, unit)}, median ${fmtValue(peer.median, unit)}.` : 'No peer range.',
    hasVal ? `This municipality: ${fmtValue(value, unit)}.` : 'This municipality: no data.',
    normText(ratio) ? `Treasury norm ${normText(ratio)}.` : '',
  ].join(' ');

  return (
    <svg className="rangebar" width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={desc}>
      <title>{desc}</title>
      {(hasLo || hasHi) && (
        <rect className="rb-norm" x={Math.min(normX1, normX2)} y={2} width={Math.abs(normX2 - normX1)} height={H - 4} />
      )}
      {hasPeer && (
        <>
          <line className="rb-whisker" x1={x(peer.min)} x2={x(peer.max)} y1={mid} y2={mid} />
          <line className="rb-whisker" x1={x(peer.min)} x2={x(peer.min)} y1={mid - 4} y2={mid + 4} />
          <line className="rb-whisker" x1={x(peer.max)} x2={x(peer.max)} y1={mid - 4} y2={mid + 4} />
          {isNum(peer.p25) && isNum(peer.p75) && (
            <rect className="rb-box" x={x(peer.p25)} y={mid - 6} width={Math.max(1, x(peer.p75) - x(peer.p25))} height={12} />
          )}
          {isNum(peer.median) && <line className="rb-median" x1={x(peer.median)} x2={x(peer.median)} y1={mid - 8} y2={mid + 8} />}
        </>
      )}
      {hasVal && (
        <polygon className="rb-marker" points={`${x(value)},${mid - 10} ${x(value) + 6},${mid} ${x(value)},${mid + 10} ${x(value) - 6},${mid}`} />
      )}
    </svg>
  );
}

export function RangeLegend() {
  return (
    <ul className="rb-legend" aria-label="Range bar legend">
      <li><svg width="24" height="12" aria-hidden="true"><line className="rb-whisker" x1="1" x2="23" y1="6" y2="6" /></svg> Peer min–max</li>
      <li><svg width="24" height="12" aria-hidden="true"><rect className="rb-box" x="3" y="1" width="18" height="10" /></svg> Peer p25–p75</li>
      <li><svg width="12" height="12" aria-hidden="true"><line className="rb-median" x1="6" x2="6" y1="0" y2="12" /></svg> Peer median</li>
      <li><svg width="14" height="14" aria-hidden="true"><polygon className="rb-marker" points="7,1 13,7 7,13 1,7" /></svg> This municipality</li>
      <li><svg width="24" height="12" aria-hidden="true"><rect className="rb-norm" x="2" y="1" width="20" height="10" /></svg> Treasury norm band</li>
    </ul>
  );
}
