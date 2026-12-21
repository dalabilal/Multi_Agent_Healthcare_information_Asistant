import { useState } from "react";
import { Clock } from "lucide-react";
import { api } from "../../services/api";
import useAsync from "../../utils/useAsync";
import { formatDay, formatLabel } from "../../utils/format";
import { Badge, Card, Empty, ErrorBox, Loading } from "../common/Common";

const TYPES = ["patient_registered", "document_uploaded", "xray_uploaded", "lab_results", "xray_analyzed",
  "medication_change", "condition_new", "analysis_run", "report_generated", "profile_updated", "change_resolved"];

export default function TimelineTab({ patientId, version }) {
  const [order, setOrder] = useState("desc");
  const [eventType, setEventType] = useState("");
  const { data, error, loading, reload } = useAsync(
    () => api.timeline(patientId, { order, eventType: eventType || undefined }),
    [patientId, order, eventType, version],
  );

  return (
    <Card title="Patient timeline" icon={<Clock size={18} />}
      actions={
        <div className="filters">
          <select aria-label="Event type" value={eventType} onChange={(e) => setEventType(e.target.value)}>
            <option value="">All events</option>
            {TYPES.map((t) => <option key={t} value={t}>{formatLabel(t)}</option>)}
          </select>
          <select aria-label="Order" value={order} onChange={(e) => setOrder(e.target.value)}>
            <option value="desc">Newest first</option>
            <option value="asc">Oldest first</option>
          </select>
        </div>
      }>
      <p className="muted">Events are ordered by their clinical date when a document provides one, otherwise by the date they were recorded.</p>
      {loading && !data && <Loading text="Loading timeline…" />}
      <ErrorBox error={error} onRetry={reload} />
      {data && data.length === 0 && <Empty title="No events yet">Events appear as you add files and run analyses.</Empty>}
      {data && data.length > 0 && (
        <ol className="timeline scroll-region scroll-tall" aria-label="Timeline events">
          {data.map((e) => (
            <li key={e.event_id} className={`timeline-item type-${e.event_type}`}>
              <span className="timeline-dot" />
              <div className="timeline-body">
                <div className="timeline-meta">
                  <time dateTime={e.event_date}>{formatDay(e.event_date)}</time>
                  <Badge tone="muted">{formatLabel(e.event_type)}</Badge>
                  {e.date_source && e.date_source !== "recorded" && <Badge tone="info">{formatLabel(e.date_source)}</Badge>}
                </div>
                <strong className="wrap">{e.title}</strong>
                {e.description && <p className="wrap">{e.description}</p>}
                {e.source_name && <small className="muted wrap">Source: {e.source_name}</small>}
              </div>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
