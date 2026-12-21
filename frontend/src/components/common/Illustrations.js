// Small inline SVG illustrations for empty states (no external assets).
const common = { viewBox: "0 0 120 90", width: 120, height: 90, "aria-hidden": "true", focusable: "false" };

export const ILLUSTRATIONS = {
  documents: (
    <svg {...common}>
      <rect x="22" y="14" width="52" height="64" rx="8" fill="#e7f5ef" stroke="#329b8d" strokeWidth="2" />
      <rect x="40" y="22" width="52" height="64" rx="8" fill="#fff" stroke="#173447" strokeWidth="2" />
      <path d="M50 40h32M50 50h32M50 60h20" stroke="#329b8d" strokeWidth="3" strokeLinecap="round" />
      <circle cx="90" cy="20" r="9" fill="#e98a72" /><path d="M86 20h8M90 16v8" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  ),
  timeline: (
    <svg {...common}>
      <path d="M12 46h96" stroke="#c4d8d0" strokeWidth="3" strokeLinecap="round" />
      <circle cx="30" cy="46" r="8" fill="#fff" stroke="#329b8d" strokeWidth="3" />
      <circle cx="60" cy="46" r="8" fill="#fff" stroke="#e9a93b" strokeWidth="3" />
      <circle cx="90" cy="46" r="8" fill="#fff" stroke="#e98a72" strokeWidth="3" />
      <rect x="18" y="14" width="24" height="12" rx="6" fill="#329b8d" /><path d="M30 26v12" stroke="#329b8d" strokeWidth="2" />
      <rect x="48" y="64" width="24" height="12" rx="6" fill="#e9a93b" /><path d="M60 54v10" stroke="#e9a93b" strokeWidth="2" />
      <rect x="78" y="14" width="24" height="12" rx="6" fill="#e98a72" /><path d="M90 26v12" stroke="#e98a72" strokeWidth="2" />
    </svg>
  ),
  pills: (
    <svg {...common}>
      <rect x="20" y="30" width="56" height="26" rx="13" transform="rotate(-25 48 43)" fill="#e7f5ef" stroke="#329b8d" strokeWidth="2.4" />
      <path d="M48 24l-12 28" transform="rotate(-25 48 43) translate(0 0)" stroke="#329b8d" strokeWidth="2" />
      <circle cx="86" cy="58" r="14" fill="#fff" stroke="#173447" strokeWidth="2.4" /><path d="M76 58h20" stroke="#173447" strokeWidth="2.4" />
    </svg>
  ),
  xray: (
    <svg {...common}>
      <rect x="26" y="10" width="68" height="70" rx="10" fill="#173447" />
      <path d="M60 24v46M48 34c-8 4-12 14-10 26M72 34c8 4 12 14 10 26M44 40h32M46 50h28" stroke="#9bd8c6" strokeWidth="2.4" strokeLinecap="round" fill="none" />
    </svg>
  ),
  chat: (
    <svg {...common}>
      <rect x="18" y="14" width="64" height="40" rx="14" fill="#e7f5ef" stroke="#329b8d" strokeWidth="2" />
      <path d="M34 54l-6 14 18-14" fill="#e7f5ef" stroke="#329b8d" strokeWidth="2" strokeLinejoin="round" />
      <rect x="48" y="40" width="54" height="34" rx="12" fill="#173447" />
      <circle cx="64" cy="57" r="3" fill="#fff" /><circle cx="75" cy="57" r="3" fill="#fff" /><circle cx="86" cy="57" r="3" fill="#fff" />
    </svg>
  ),
  shield: (
    <svg {...common}>
      <path d="M60 10l32 12v22c0 20-14 32-32 38C42 76 28 64 28 44V22z" fill="#e7f5ef" stroke="#329b8d" strokeWidth="2.4" strokeLinejoin="round" />
      <path d="M46 46l10 10 18-20" stroke="#329b8d" strokeWidth="4" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  ),
  people: (
    <svg {...common}>
      <circle cx="44" cy="34" r="14" fill="#e7f5ef" stroke="#329b8d" strokeWidth="2.4" />
      <path d="M16 78c2-18 14-26 28-26s26 8 28 26" fill="#e7f5ef" stroke="#329b8d" strokeWidth="2.4" strokeLinecap="round" />
      <circle cx="84" cy="38" r="11" fill="#fff" stroke="#173447" strokeWidth="2.4" />
      <path d="M70 76c1-12 8-18 17-18s16 6 17 18" fill="#fff" stroke="#173447" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  ),
};
