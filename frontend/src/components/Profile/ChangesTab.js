import { useState } from "react";
import { Check, GitCompare, X } from "lucide-react";
import { api } from "../../services/api";
import useAsync from "../../utils/useAsync";
import { formatDate, formatLabel } from "../../utils/format";
import { Badge, Card, Empty, ErrorBox, Loading } from "../common/Common";

function Snapshot({ label, value }) {
  if (!value) return null;
  const parts = Object.entries(value)
    .filter(([, v]) => v !== null && v !== undefined && typeof v !== "object")
    .map(([k, v]) => `${formatLabel(k)}: ${v}`);
  if (!parts.length) return null;
  return <p className="snapshot wrap"><strong>{label}:</strong> {parts.join(" · ")}</p>;
}

export default function ChangesTab({ patientId, version, onResolved }) {
  const { data, error, loading, reload } = useAsync(() => api.changes(patientId), [patientId, version]);
  const [busy, setBusy] = useState(null);
  const [actionError, setActionError] = useState(null);

  const resolve = async (id, action) => {
    setBusy(id);
    setActionError(null);
    try {
      await api.resolveChange(patientId, id, action);
      await reload({ silent: true });
      onResolved?.();
    } catch (e) {
      setActionError(e);
    } finally {
      setBusy(null);
    }
  };

  const pending = (data || []).filter((c) => c.status === "pending");
  const other = (data || []).filter((c) => c.status !== "pending");

  return (
    <Card title="Detected changes" icon={<GitCompare size={18} />}>
      <p className="muted">
        Changes are proposals. Nothing is applied to the saved profile until you accept it; a change in a value is never a diagnosis.
      </p>
      {loading && !data && <Loading text="Loading changes…" />}
      <ErrorBox error={error} onRetry={reload} />
      <ErrorBox error={actionError} />
      {data && data.length === 0 && <Empty title="No changes detected">Upload a newer report to compare it with earlier information.</Empty>}
      {pending.length > 0 && (
        <>
          <h5>Waiting for review ({pending.length})</h5>
          <ul className="change-list scroll-region" aria-label="Pending changes">
            {pending.map((c) => (
              <li key={c.change_id} className="change-card">
                <div className="badge-row">
                  <Badge tone="info">{formatLabel(c.category)}</Badge>
                  <Badge tone="warn">{formatLabel(c.change_type)}</Badge>
                </div>
                <strong className="wrap">{c.message}</strong>
                <Snapshot label="Before" value={c.previous} />
                <Snapshot label="Now" value={c.current} />
                {c.filename && <small className="muted wrap">From {c.filename}</small>}
                <div className="inline-actions">
                  <button type="button" className="btn btn-small btn-primary" disabled={busy === c.change_id}
                    onClick={() => resolve(c.change_id, "accept")}>
                    <Check size={14} /> Accept
                  </button>
                  <button type="button" className="btn btn-small btn-ghost" disabled={busy === c.change_id}
                    onClick={() => resolve(c.change_id, "dismiss")}>
                    <X size={14} /> Dismiss
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
      {other.length > 0 && (
        <>
          <h5>Already handled or informational ({other.length})</h5>
          <ul className="change-list scroll-region scroll-short" aria-label="Other changes">
            {other.map((c) => (
              <li key={c.change_id} className="change-card muted-card">
                <div className="badge-row">
                  <Badge tone="muted">{formatLabel(c.category)}</Badge>
                  <Badge tone="muted">{formatLabel(c.change_type)}</Badge>
                  <Badge tone={c.status === "accepted" ? "ok" : "muted"}>{c.status}</Badge>
                </div>
                <span className="wrap">{c.message}</span>
                <Snapshot label="Before" value={c.previous} />
                <Snapshot label="Now" value={c.current} />
                {c.resolved_at && <small className="muted">Resolved {formatDate(c.resolved_at)}</small>}
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}
