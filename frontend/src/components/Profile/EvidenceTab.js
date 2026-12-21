import { useState } from "react";
import { Eye, ShieldCheck } from "lucide-react";
import { api } from "../../services/api";
import useAsync from "../../utils/useAsync";
import { formatDay, formatLabel, VERIFICATION } from "../../utils/format";
import { Badge, Card, Empty, ErrorBox, Loading, VerificationBadge } from "../common/Common";

const CATEGORIES = ["medication", "condition", "allergy", "medical_history", "lab_result",
  "clinical_finding", "exam_date", "xray_prediction", "drug_interaction"];

export default function EvidenceTab({ patientId, version, onViewSource }) {
  const [category, setCategory] = useState("");
  const [verification, setVerification] = useState("");
  const { data, error, loading, reload } = useAsync(
    () => api.evidence(patientId, { category: category || undefined, verification: verification || undefined }),
    [patientId, category, verification, version],
  );

  return (
    <Card title="Evidence Explorer" icon={<ShieldCheck size={18} />}
      actions={
        <div className="filters">
          <select aria-label="Category" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All categories</option>
            {CATEGORIES.map((c) => <option key={c} value={c}>{formatLabel(c)}</option>)}
          </select>
          <select aria-label="Verification status" value={verification} onChange={(e) => setVerification(e.target.value)}>
            <option value="">All statuses</option>
            {Object.entries(VERIFICATION).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
        </div>
      }>
      <p className="muted">
        Every item shows where it came from. Items marked “Model prediction” or “Not evaluated” are not document facts.
      </p>
      {loading && !data && <Loading text="Loading evidence…" />}
      <ErrorBox error={error} onRetry={reload} />
      {data && data.length === 0 && <Empty title="No evidence found">Upload documents and run an analysis, or relax the filters.</Empty>}
      {data && data.length > 0 && (
        <>
          <p className="muted">{data.length} item(s)</p>
          <ul className="evidence-items scroll-region scroll-tall" aria-label="Evidence items">
            {data.map((e) => (
              <li key={e.finding_id} className="evidence-item">
                <div className="badge-row">
                  <Badge tone="info">{formatLabel(e.category)}</Badge>
                  <VerificationBadge status={e.verification_status} />
                  {e.confidence != null && <Badge tone="muted">Confidence {Math.round(e.confidence * 100)}%</Badge>}
                </div>
                <strong className="wrap">{e.label}{e.details?.value ? `: ${e.details.value}${e.details.unit ? ` ${e.details.unit}` : ""}` : ""}</strong>
                {e.excerpt && <blockquote className="wrap">“{e.excerpt}”</blockquote>}
                <small className="muted wrap">
                  {e.source_kind === "document" && <>Document: {e.filename || e.file_id}{e.page_number ? ` · page ${e.page_number}` : ""}</>}
                  {e.source_kind === "model_output" && <>Model output{e.filename ? ` for ${e.filename}` : ""}</>}
                  {e.source_kind === "dataset" && <>Drug interaction dataset</>}
                  {e.source_kind === "profile" && <>Saved patient profile</>}
                  {e.observed_date ? ` · ${formatDay(e.observed_date)}` : ""}
                </small>
                {e.can_view_source && e.page_number && (
                  <div className="inline-actions">
                    <button type="button" className="btn btn-small btn-ghost"
                      onClick={() => onViewSource({ fileId: e.file_id, page: e.page_number, excerpt: e.excerpt || e.label, filename: e.filename })}>
                      <Eye size={14} /> View source
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}
