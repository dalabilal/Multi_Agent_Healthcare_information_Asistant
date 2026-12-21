import { ArrowRight, CalendarDays, Clock } from "lucide-react";
import { formatDay, formatLabel } from "../../utils/format";
import { eventClock } from "../../utils/timelineModel";
import { Badge } from "../common/Common";
import { TypeIcon } from "./icons";

function Tile({ tile }) {
  return (
    <li className={`tl-tile tl-tile-${tile.kind}`}>
      <span className="tl-tile-label wrap">{tile.label}</span>
      {tile.kind === "lab" && (
        <>
          {tile.previous != null && tile.previous !== "" && (
            <span className="tl-tile-prev">{tile.previous} <ArrowRight size={11} aria-label="changed to" /></span>
          )}
          <strong>{tile.value}<small> {tile.unit || ""}</small></strong>
          {tile.difference != null && <small className="tl-tile-diff">{tile.difference > 0 ? "+" : ""}{tile.difference} vs before</small>}
          {tile.flag && <Badge tone={tile.flag === "normal" ? "ok" : "warn"}>{tile.flag}</Badge>}
          {tile.range && <small className="muted">range {tile.range}</small>}
        </>
      )}
      {tile.kind === "med" && (
        <>
          {tile.previous && <span className="tl-tile-prev">{tile.previous} <ArrowRight size={11} aria-label="changed to" /></span>}
          <strong className="wrap">{tile.value}</strong>
          {tile.note && <small className="muted">{tile.note}</small>}
        </>
      )}
      {(tile.kind === "score" || tile.kind === "count") && (
        <>
          <strong>{tile.value}</strong>
          {tile.note && <small className="muted">{tile.note}</small>}
        </>
      )}
    </li>
  );
}

export default function TimelineFeed({ events, highlightId }) {
  return (
    <ol className="tl-feed" aria-label="Timeline events">
      {events.map((e) => {
        const clock = eventClock(e);
        return (
          <li key={e.event_id} id={`tl-card-${e.event_id}`} data-testid={`tl-card-${e.event_id}`}
            className={`tl-item ${highlightId === e.event_id ? "is-highlighted" : ""}`} style={{ "--c": e.meta.color }}>
            <div className="tl-side">
              <span className="tl-badge-circle"><TypeIcon name={e.meta.icon} size={20} /><b>{e.meta.badge}</b></span>
              {clock && <span className="tl-when"><Clock size={13} /> {clock}</span>}
              <span className="tl-when"><CalendarDays size={13} /> {formatDay(e.event_date)}</span>
            </div>
            <article className="tl-card">
              <header className="tl-card-head">
                <h4 className="wrap">{e.title}</h4>
                <span className="tl-chip">{e.meta.pill}</span>
              </header>
              <div className="tl-card-body">
                {e.description && <p className="wrap">{e.description}</p>}
                <small className="muted wrap">
                  {e.source_name ? `From ${e.source_name} · ` : ""}
                  {e.date_source && e.date_source !== "recorded" ? `Date taken from the ${formatLabel(e.date_source).toLowerCase()}` : "Date this was recorded"}
                </small>
              </div>
              {e.tiles.length > 0 && <ul className="tl-tiles">{e.tiles.map((t) => <Tile key={t.key} tile={t} />)}</ul>}
            </article>
          </li>
        );
      })}
    </ol>
  );
}
