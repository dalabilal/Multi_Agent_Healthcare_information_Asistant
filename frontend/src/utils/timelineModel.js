// Pure helpers that turn the API's timeline events (+ findings and detected
// changes) into what the timeline UI draws. No data is invented here.
import { formatLabel } from "./format";

export const GROUPS = {
  registration: { label: "Registered", color: "#8fa3a0", css: "muted" },
  reports: { label: "Reports", color: "#e9a93b", css: "amber" },
  labs: { label: "Lab results", color: "#3aa99b", css: "teal" },
  medicines: { label: "Medicines", color: "#1f3d52", css: "navy" },
  xray: { label: "X-ray", color: "#e07a62", css: "coral" },
  changes: { label: "Changes", color: "#8a67cf", css: "purple" },
};

export const FEED_TABS = [
  { id: "all", label: "All activity", groups: null },
  { id: "reports", label: "Reports", groups: ["reports"] },
  { id: "labs", label: "Lab results", groups: ["labs"] },
  { id: "medicines", label: "Medicines", groups: ["medicines"] },
  { id: "xray", label: "X-ray", groups: ["xray"] },
  { id: "changes", label: "Changes", groups: ["changes"] },
];

export const RANGES = [
  { id: "30", label: "Last 30 days", days: 30 },
  { id: "90", label: "Last 90 days", days: 90 },
  { id: "365", label: "Last year", days: 365 },
  { id: "1825", label: "Last 5 years", days: 1825 },
  { id: "all", label: "All records", days: null },
];

const TYPE_META = {
  patient_registered: { group: "registration", pill: "REGISTERED", badge: "Registration", icon: "user" },
  document_uploaded: { group: "reports", pill: "NEW REPORT", badge: "Report", icon: "file" },
  xray_uploaded: { group: "xray", pill: "NEW X-RAY", badge: "X-ray", icon: "image" },
  lab_results: { group: "labs", pill: "NEW LAB REPORT", badge: "Lab results", icon: "flask" },
  xray_analyzed: { group: "xray", pill: "X-RAY ANALYSED", badge: "X-ray analysis", icon: "scan" },
  medication_change: { group: "medicines", pill: "MEDICATION", badge: "Medicine", icon: "pill" },
  condition_new: { group: "changes", pill: "NEW FINDING", badge: "New finding", icon: "alert" },
  analysis_run: { group: "reports", pill: "ANALYSIS RUN", badge: "Analysis", icon: "activity" },
  report_generated: { group: "reports", pill: "REPORT READY", badge: "Report", icon: "file" },
  profile_updated: { group: "changes", pill: "PROFILE UPDATED", badge: "Profile", icon: "edit" },
  change_resolved: { group: "changes", pill: "CHANGE REVIEWED", badge: "Review", icon: "check" },
};

export function metaFor(event) {
  const m = rawMetaFor(event);
  return { ...m, color: (GROUPS[m.group] || GROUPS.reports).color };
}

function rawMetaFor(event) {
  const base = TYPE_META[event.event_type] || { group: "reports", pill: formatLabel(event.event_type).toUpperCase(), badge: formatLabel(event.event_type), icon: "file" };
  if (event.event_type === "medication_change") {
    const t = String(event.title || "").toLowerCase();
    const pill = t.includes("dose") ? "DOSE CHANGE" : t.includes("discontinu") ? "MAYBE STOPPED" : t.includes("new") ? "NEW MEDICATION" : base.pill;
    return { ...base, pill };
  }
  return base;
}

const DAY = 86400000;
export const toTime = (value) => {
  const t = new Date(value).getTime();
  return Number.isNaN(t) ? 0 : t;
};

export function filterByRange(events, { range = "all", from = "", to = "" } = {}, now = Date.now()) {
  const fromT = from ? toTime(`${from}T00:00:00Z`) : null;
  const toT = to ? toTime(`${to}T23:59:59Z`) : null;
  if (fromT !== null || toT !== null) {
    return events.filter((e) => {
      const t = toTime(e.event_date);
      return (fromT === null || t >= fromT) && (toT === null || t <= toT);
    });
  }
  const days = RANGES.find((r) => r.id === range)?.days;
  if (!days) return events;
  return events.filter((e) => toTime(e.event_date) >= now - days * DAY);
}

const snapshotText = (s) => {
  if (!s) return null;
  return s.original || s.value || [s.dose, s.frequency].filter(Boolean).join(" ") || null;
};

// Adds `tiles` (small structured facts) to each event, from real findings/changes only.
export function enrichEvents(events, evidence = [], changes = []) {
  return events.map((e) => {
    const meta = metaFor(e);
    const tiles = [];
    if (e.event_type === "lab_results") {
      evidence
        .filter((f) => f.category === "lab_result" && f.file_id === e.file_id)
        .forEach((f) => {
          const ch = changes.find((c) => c.change_type === "lab_value_changed" && c.file_id === e.file_id
            && String(c.subject).toLowerCase() === String(f.label).toLowerCase());
          tiles.push({
            key: f.finding_id, kind: "lab", label: formatLabel(f.label), value: f.details?.value, unit: f.details?.unit,
            flag: f.details?.reference_range ? f.details?.flag : null, range: f.details?.reference_range || null,
            previous: ch?.previous?.value ?? null, difference: ch?.current?.difference ?? null,
          });
        });
    } else if (e.event_type === "medication_change") {
      const ch = changes.find((c) => c.change_id === e.source_id);
      if (ch) {
        tiles.push({
          key: ch.change_id, kind: "med", label: formatLabel(ch.subject), value: snapshotText(ch.current) || "—",
          previous: snapshotText(ch.previous), note: formatLabel(ch.change_type),
        });
      }
    } else if (e.event_type === "xray_analyzed") {
      evidence
        .filter((f) => f.category === "xray_prediction" && f.run_id === e.run_id)
        .sort((a, b) => (b.details?.score || 0) - (a.details?.score || 0))
        .slice(0, 4)
        .forEach((f) => tiles.push({
          key: f.finding_id, kind: "score", label: formatLabel(f.label),
          value: `${((f.details?.score || 0) * 100).toFixed(1)}%`, note: "model score",
        }));
    } else if (e.event_type === "document_uploaded") {
      const count = (cat) => evidence.filter((f) => f.file_id === e.file_id && f.category === cat).length;
      [["Medicines", "medication"], ["Tests", "lab_result"], ["Allergies", "allergy"], ["Conditions", "condition"]]
        .forEach(([label, cat]) => { const n = count(cat); if (n) tiles.push({ key: cat, kind: "count", label, value: n }); });
    }
    return { ...e, meta, tiles };
  });
}

// Insert a year marker whenever the year changes (events must be oldest -> newest).
export function withYearMarkers(ascEvents) {
  const out = [];
  let year = null;
  ascEvents.forEach((e) => {
    const y = new Date(e.event_date).getUTCFullYear();
    if (y !== year) {
      out.push({ kind: "year", year: y, key: `year-${y}` });
      year = y;
    }
    out.push({ kind: "event", event: e, key: e.event_id });
  });
  return out;
}

export function eventClock(e) {
  // Only recorded timestamps carry a meaningful time of day.
  if (e.date_source && e.date_source !== "recorded") return null;
  const d = new Date(e.event_date);
  if (Number.isNaN(d.getTime())) return null;
  const hms = d.toISOString().slice(11, 16);
  return hms === "00:00" ? null : hms;
}
