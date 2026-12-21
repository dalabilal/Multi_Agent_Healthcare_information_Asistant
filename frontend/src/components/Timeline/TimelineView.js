import { useMemo, useState } from "react";
import { CalendarRange, Clock } from "lucide-react";
import { api } from "../../services/api";
import useAsync from "../../utils/useAsync";
import useNarrowScreen from "../../utils/useNarrowScreen";
import { FEED_TABS, GROUPS, RANGES, enrichEvents, filterByRange, toTime } from "../../utils/timelineModel";
import { Card, Empty, ErrorBox, Loading } from "../common/Common";
import HorizontalTimeline from "./HorizontalTimeline";
import VerticalTimeline from "./VerticalTimeline";
import TimelineFeed from "./TimelineFeed";

export default function TimelineView({ patientId, version }) {
  const { data, error, loading, reload } = useAsync(async () => {
    const [events, evidence, changes] = await Promise.all([
      api.timeline(patientId, { order: "asc" }),
      api.evidence(patientId).catch(() => []),
      api.changes(patientId).catch(() => []),
    ]);
    return { events, evidence, changes };
  }, [patientId, version]);

  const [range, setRange] = useState("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [tab, setTab] = useState("all");
  const [highlightId, setHighlightId] = useState(null);
  const narrow = useNarrowScreen(700);

  const enriched = useMemo(
    () => (data ? enrichEvents(data.events, data.evidence, data.changes) : []),
    [data],
  );
  const inRange = useMemo(() => filterByRange(enriched, { range, from, to }), [enriched, range, from, to]);
  const registration = enriched.find((e) => e.event_type === "patient_registered");
  const tabGroups = FEED_TABS.find((t) => t.id === tab)?.groups;
  const feed = useMemo(
    () => inRange
      .filter((e) => !tabGroups || tabGroups.includes(e.meta.group))
      .sort((a, b) => toTime(b.event_date) - toTime(a.event_date)),
    [inRange, tabGroups],
  );

  const select = (event) => {
    if (!feed.some((e) => e.event_id === event.event_id)) setTab("all");
    setHighlightId(event.event_id);
    setTimeout(() => {
      document.getElementById(`tl-card-${event.event_id}`)?.scrollIntoView?.({ behavior: "smooth", block: "center" });
    }, 30);
  };

  const pickRange = (id) => { setRange(id); setFrom(""); setTo(""); };
  const legend = ["reports", "labs", "medicines", "xray", "changes"];

  return (
    <Card className="tl-card-shell" title="Patient timeline" icon={<Clock size={18} />}
      actions={
        <div className="tl-legend" aria-label="Legend">
          {legend.map((g) => (
            <span key={g} className="tl-legend-chip" style={{ "--c": GROUPS[g].color }}>{GROUPS[g].label}</span>
          ))}
        </div>
      }>
      <p className="muted">Everything that happened for this patient, from the first registration to the latest report.
        Click a coloured label to jump to its details below. Dates come from the documents when they state one.</p>

      <div className="tl-filters">
        <div className="tl-range" role="group" aria-label="Date range">
          {RANGES.map((r) => (
            <button key={r.id} type="button" className={`tl-range-btn ${!from && !to && range === r.id ? "active" : ""}`}
              aria-pressed={!from && !to && range === r.id} onClick={() => pickRange(r.id)}>{r.label}</button>
          ))}
        </div>
        <span className="tl-or">OR</span>
        <label className="tl-date-input"><CalendarRange size={14} /><span className="sr-only">From date</span>
          <input type="date" aria-label="From date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <span className="tl-or">TO</span>
        <label className="tl-date-input"><CalendarRange size={14} /><span className="sr-only">To date</span>
          <input type="date" aria-label="To date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
      </div>

      {loading && !data && <Loading text="Building the timeline…" />}
      <ErrorBox error={error} onRetry={reload} />
      {data && data.events.length === 0 && (
        <Empty art="timeline" title="Nothing on the timeline yet">Events appear here as you add reports and X-rays or run an analysis.</Empty>
      )}
      {data && data.events.length > 0 && inRange.length === 0 && (
        <Empty art="timeline" title="No events in this date range">Try “All records” or choose different dates.</Empty>
      )}

      {inRange.length > 0 && (narrow
        ? <VerticalTimeline events={inRange} activeId={highlightId} onSelect={select} />
        : <HorizontalTimeline events={inRange} registration={registration} activeId={highlightId} onSelect={select} />)}

      {inRange.length > 0 && (
        <>
          <div className="tl-tabs" role="tablist" aria-label="Timeline filter">
            {FEED_TABS.map((t) => (
              <button key={t.id} type="button" role="tab" aria-selected={tab === t.id}
                className={`tl-tab ${tab === t.id ? "active" : ""}`} onClick={() => setTab(t.id)}>{t.label}</button>
            ))}
          </div>
          <div className="tl-feed-scroll scroll-region scroll-tall" data-testid="timeline-feed">
            {feed.length === 0
              ? <Empty art="timeline" title="Nothing here yet">No events of this kind in the selected dates.</Empty>
              : <TimelineFeed events={feed} highlightId={highlightId} />}
          </div>
        </>
      )}
    </Card>
  );
}
