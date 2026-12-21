import { formatDay } from "../../utils/format";
import { eventClock, toTime } from "../../utils/timelineModel";
import { TypeIcon } from "./icons";

// Compact vertical layout for phones (right-hand mock-up of the reference).
export default function VerticalTimeline({ events, activeId, onSelect }) {
  const desc = [...events].sort((a, b) => toTime(b.event_date) - toTime(a.event_date));
  return (
    <ol className="vtl" data-testid="vertical-timeline" aria-label="Timeline">
      {desc.map((e) => (
        <li key={e.event_id} className="vtl-item" style={{ "--c": e.meta.color }}>
          <span className="vtl-dot" />
          <button type="button" className={`vtl-pill ${activeId === e.event_id ? "active" : ""}`} onClick={() => onSelect(e)}
            aria-label={`${e.meta.pill} ${formatDay(e.event_date)}`}>
            <TypeIcon name={e.meta.icon} size={13} /> <span>{e.meta.pill}</span>
          </button>
          <time className="vtl-date" dateTime={e.event_date}>
            {formatDay(e.event_date)}{eventClock(e) ? ` · ${eventClock(e)}` : ""}
          </time>
        </li>
      ))}
    </ol>
  );
}
