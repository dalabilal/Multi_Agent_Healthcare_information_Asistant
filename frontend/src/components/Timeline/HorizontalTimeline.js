import { formatDay } from "../../utils/format";
import { toTime, withYearMarkers } from "../../utils/timelineModel";
import { TypeIcon } from "./icons";

// The reference-style track: a line with round nodes, year pills, and coloured
// label pills that alternate above/below the line on thin stems.
export default function HorizontalTimeline({ events, registration, activeId, onSelect }) {
  const asc = events
    .filter((e) => e.event_type !== "patient_registered")
    .sort((a, b) => toTime(a.event_date) - toTime(b.event_date));
  const items = withYearMarkers(asc);
  let n = -1;

  return (
    <div className="htl" data-testid="horizontal-timeline">
      <div className="htl-scroll scroll-x" tabIndex={0} aria-label="Timeline, scroll sideways">
        <div className="htl-track">
          <div className="htl-line" />
          <div className="htl-start">
            {registration && (
              <button type="button" className={`htl-enrolled ${activeId === registration.event_id ? "active" : ""}`}
                onClick={() => onSelect(registration)} aria-label={`Registered on ${formatDay(registration.event_date)}`}>
                ENROLLED {formatDay(registration.event_date)}
              </button>
            )}
            <span className="htl-node htl-node-start" style={{ "--c": "#8fa3a0" }}><TypeIcon name="user" size={12} /></span>
          </div>
          {items.map((item) => {
            if (item.kind === "year") {
              return <div key={item.key} className="htl-year"><span>{item.year}</span></div>;
            }
            n += 1;
            const e = item.event;
            const above = n % 2 === 0;
            const level = Math.floor(n / 2) % 2;
            const color = e.meta.color;
            return (
              <div key={item.key} className={`htl-slot ${above ? "above" : "below"} level-${level}`}
                style={{ "--c": color }}>
                <span className="htl-stem" />
                <button type="button" className={`htl-pill ${activeId === e.event_id ? "active" : ""}`}
                  onClick={() => onSelect(e)} title={`${e.title} · ${formatDay(e.event_date)}`}
                  aria-label={`${e.meta.pill} ${formatDay(e.event_date)}`}>
                  <TypeIcon name={e.meta.icon} size={12} />
                  <span>{e.meta.pill}</span>
                </button>
                <button type="button" className={`htl-node ${activeId === e.event_id ? "active" : ""}`}
                  onClick={() => onSelect(e)} aria-label={`Show ${e.title}`} tabIndex={-1} />
                <time className="htl-date" dateTime={e.event_date}>{formatDay(e.event_date)}</time>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
