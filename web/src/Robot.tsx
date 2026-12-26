import { Mood } from './mood';

/** Only a picture. The words next to it say the same, so screen readers skip it. */
export function Robot({ mood, moves }: { mood: Mood; moves: boolean }) {
  return (
    <svg className={`robot ${moves ? 'moves ' : ''}${mood}`} viewBox="0 0 140 140" width="140" height="140" aria-hidden="true">
      <ellipse className="shadow" cx="66" cy="133" rx="34" ry="4" />
      <g className="all">
        <path className="stem" d="M66 26V14" />
        <circle className="lamp" cx="66" cy="11" r="5" />
        <rect className="shell" x="28" y="26" width="76" height="54" rx="18" />
        <rect className="screen" x="37" y="36" width="58" height="34" rx="11" />
        <g className="eyes">
          {mood === 'happy' && <path className="line" d="M46 56q6-9 12 0M74 56q6-9 12 0" />}
          {mood === 'sleeping' && <path className="line" d="M46 53q6 6 12 0M74 53q6 6 12 0" />}
          {mood === 'lost' && <path className="line" d="M48 49l8 8m0-8l-8 8M76 49l8 8m0-8l-8 8" />}
          {!['happy', 'sleeping', 'lost'].includes(mood) && <><circle cx="52" cy="53" r="6" /><circle cx="80" cy="53" r="6" /></>}
          {mood === 'help' && <path className="line" d="M45 45l11-4M87 45l-11-4" />}
        </g>
        <rect className="shell" x="42" y="85" width="48" height="36" rx="12" />
        <circle className="heart" cx="66" cy="103" r="5" />
        <path className="arm" d="M42 95q-13 4-13 17" />
        <g className="hand">
          <path className="arm" d="M90 95q13 0 18-10" />
          {mood === 'looking' && <g className="tool"><circle cx="117" cy="67" r="11" /><path d="M112 77l-4 8" /></g>}
          {mood === 'fixing' && <g className="tool"><path d="M108 86l7-20M108 57q-2 9 7 10 9 2 11-7" /></g>}
        </g>
      </g>
      {mood === 'waiting' && <text className="sign" x="112" y="42">?</text>}
      {mood === 'help' && <text className="sign" x="112" y="42">!</text>}
      {mood === 'sleeping' && <><text className="sign z" x="106" y="38">z</text><text className="sign z two" x="118" y="24">z</text></>}
    </svg>
  );
}
