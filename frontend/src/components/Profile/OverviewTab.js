import { useState } from "react";
import { Activity, AlertTriangle, ClipboardCheck, FileText, GitCompare, Pencil, Pill, Stethoscope, TestTube2, UserRound } from "lucide-react";
import { api } from "../../services/api";
import useAsync from "../../utils/useAsync";
import { formatDate, formatDay, formatLabel, formatScore } from "../../utils/format";
import useCountUp from "../../utils/useCountUp";
import { Badge, Card, Empty, ErrorBox, Loading, IdentityBadge } from "../common/Common";
import PatientForm from "../Patients/PatientForm";

function Chips({ items, empty = "None recorded" }) {
  if (!items?.length) return <span className="muted">{empty}</span>;
  return <div className="chips">{items.map((x, i) => <span className="chip wrap" key={`${x}-${i}`}>{x}</span>)}</div>;
}

function StatCard({ icon: Icon, label, value, tone, hint, onClick }) {
  const shown = useCountUp(value);
  return (
    <button type="button" className={`stat-card stat-${tone}`} onClick={onClick} aria-label={`${label}: ${value}. ${hint}`}>
      <span className="stat-icon"><Icon size={20} /></span>
      <span className="stat-value" aria-hidden="true">{shown}</span>
      <span className="stat-label" aria-hidden="true">{label}</span>
      <small aria-hidden="true">{hint}</small>
    </button>
  );
}

function SourceNote({ item }) {
  return (
    <small className="muted wrap">
      {item.filename}{item.page ? ` · p.${item.page}` : ""}{item.date ? ` · ${formatDay(item.date)}` : ""}
    </small>
  );
}

export default function OverviewTab({ patientId, version, onPatientUpdated, onOpenTab }) {
  const { data: ov, error, loading, reload } = useAsync(() => api.overview(patientId), [patientId, version]);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);

  if (loading && !ov) return <Loading text="Loading case overview…" />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  if (!ov) return null;

  const p = ov.patient;
  const meds = ov.medications;
  const save = async (payload) => {
    setSaving(true);
    setSaveError(null);
    try {
      const updated = await api.updatePatient(patientId, payload);
      onPatientUpdated(updated);
      setEditing(false);
      reload({ silent: true });
    } catch (e) {
      setSaveError(e);
    } finally {
      setSaving(false);
    }
  };

  const pending = ov.pending_reviews;

  const medicineCount = new Set([
    ...meds.current_saved.map((m) => String(m).toLowerCase()),
    ...meds.mentioned_in_documents.filter((m) => !m.in_saved_profile).map((m) => String(m.label).toLowerCase()),
  ]).size;
  const reviewCount = pending.pending_changes + pending.uncertain_findings;

  return (
    <div className="overview-grid">
      <div className="stat-grid span-2" aria-label="At a glance">
        <StatCard icon={Pill} tone="navy" label="Medicines" value={medicineCount} hint="Saved + found in reports" onClick={() => onOpenTab("drugs")} />
        <StatCard icon={TestTube2} tone="teal" label="Test results" value={ov.latest_labs.length} hint="Latest values" onClick={() => onOpenTab("timeline")} />
        <StatCard icon={FileText} tone="amber" label="Files" value={ov.file_counts.documents + ov.file_counts.xrays} hint="Reports and X-rays" onClick={() => onOpenTab("files")} />
        <StatCard icon={ClipboardCheck} tone="coral" label="To review" value={reviewCount} hint={reviewCount ? "Waiting for you" : "All caught up"} onClick={() => onOpenTab(pending.pending_changes ? "changes" : "evidence")} />
      </div>

      <Card title="Patient profile" icon={<UserRound size={18} />}
        actions={!editing && (
          <button type="button" className="btn btn-small btn-ghost" onClick={() => setEditing(true)}>
            <Pencil size={14} /> Edit
          </button>
        )}>
        {editing ? (
          <>
            <ErrorBox error={saveError} />
            <PatientForm initial={p} submitLabel="Save changes" busy={saving}
              onSubmit={save} onCancel={() => setEditing(false)} />
          </>
        ) : (
          <dl className="kv">
            <dt>Name</dt><dd>{p.full_name || "—"}</dd>
            <dt>Patient ID</dt><dd><code>{p.patient_id}</code></dd>
            <dt>ID number</dt><dd>{p.national_id_masked
              ? <><code>{p.national_id_masked}</code> <span className="muted">({p.id_type === "passport" ? "Passport" : "National ID"})</span></>
              : "—"}</dd>
            <dt>Age / sex</dt><dd>{[p.age != null ? `${p.age} years` : null, p.sex].filter(Boolean).join(", ") || "—"}</dd>
            <dt>Files</dt><dd>{ov.file_counts.documents} document(s), {ov.file_counts.xrays} X-ray(s)</dd>
          </dl>
        )}
      </Card>

      <Card title="Needs your attention" icon={<AlertTriangle size={18} />}>
        <ul className="plain-list">
          <li>
            <strong>{pending.pending_changes}</strong> suggested change(s) waiting for your decision{" "}
            {pending.pending_changes > 0 && (
              <button type="button" className="link-button inline" onClick={() => onOpenTab("changes")}>Review</button>
            )}
          </li>
          <li><strong>{pending.uncertain_findings}</strong> extracted item(s) not verified from source{" "}
            {pending.uncertain_findings > 0 && (
              <button type="button" className="link-button inline" onClick={() => onOpenTab("evidence")}>Open evidence</button>
            )}
          </li>
          {pending.identity_not_verified.length > 0 && (
            <li>
              <strong>{pending.identity_not_verified.length}</strong> document(s) without a verified patient ID:
              <ul className="plain-list scroll-region scroll-short">
                {pending.identity_not_verified.map((f) => (
                  <li key={f.file_id} className="wrap">{f.filename} <IdentityBadge status={f.status} /></li>
                ))}
              </ul>
            </li>
          )}
        </ul>
      </Card>

      <Card title="Medicines" icon={<Pill size={18} />} className="span-2">
        <h5>Current (saved profile)</h5>
        <Chips items={meds.current_saved} empty="No medications saved in the profile" />
        <h5>Mentioned in documents <small className="muted">(not confirmed as current)</small></h5>
        {meds.mentioned_in_documents.length ? (
          <ul className="plain-list scroll-region scroll-short">
            {meds.mentioned_in_documents.map((m) => (
              <li key={m.finding_id} className="wrap">
                <strong>{formatLabel(m.ingredient || m.label)}</strong>
                {m.dose ? ` ${m.dose}` : ""}{m.frequency && !String(m.dose || "").includes(m.frequency) ? ` ${m.frequency}` : ""}{" "}
                {!m.in_saved_profile && <Badge tone="warn">Not in saved profile</Badge>} <SourceNote item={m} />
              </li>
            ))}
          </ul>
        ) : <span className="muted">None</span>}
        <h5>Historical / discontinued</h5>
        {meds.historical.length ? (
          <ul className="plain-list scroll-region scroll-short">
            {meds.historical.map((m) => (
              <li key={m.finding_id} className="wrap">
                <strong>{formatLabel(m.ingredient || m.label)}</strong> <Badge tone="muted">Discontinued</Badge> <SourceNote item={m} />
              </li>
            ))}
          </ul>
        ) : <span className="muted">None</span>}
        <p className="score-note">{meds.note}</p>
      </Card>

      <Card title="Allergies & conditions" icon={<Stethoscope size={18} />}>
        <h5>Allergies (saved)</h5>
        <Chips items={ov.allergies.saved} />
        {ov.allergies.mentioned_in_documents.filter((a) => !a.in_saved_profile).length > 0 && (
          <>
            <h5>In documents, not saved</h5>
            <Chips items={ov.allergies.mentioned_in_documents.filter((a) => !a.in_saved_profile).map((a) => a.label)} />
          </>
        )}
        <h5>Conditions (saved)</h5>
        <Chips items={ov.conditions.saved} />
        {ov.conditions.mentioned_in_documents.filter((c) => !c.in_saved_profile).length > 0 && (
          <>
            <h5>Mentioned in documents</h5>
            <ul className="plain-list scroll-region scroll-short">
              {ov.conditions.mentioned_in_documents.filter((c) => !c.in_saved_profile).map((c, i) => (
                <li key={i} className="wrap">{c.label} {c.uncertain && <Badge tone="warn">uncertain</Badge>} <SourceNote item={c} /></li>
              ))}
            </ul>
          </>
        )}
        <h5>Medical history</h5>
        {ov.medical_history?.length ? (
          <ul className="plain-list scroll-region scroll-short">{ov.medical_history.map((h, i) => <li key={i} className="wrap">{h}</li>)}</ul>
        ) : <span className="muted">None recorded</span>}
      </Card>

      <Card title="Latest test results" icon={<TestTube2 size={18} />} className="span-2">
        {ov.latest_labs.length === 0 ? <Empty art="documents" title="No test results yet">Upload a lab report and we will list the values here.</Empty> : (
          <div className="table-scroll scroll-region">
            <table className="data-table">
              <thead><tr><th>Test</th><th>Value</th><th>Reference (from document)</th><th>Date</th><th>Compared with earlier</th><th>Source</th></tr></thead>
              <tbody>
                {ov.latest_labs.map((l) => (
                  <tr key={l.finding_id}>
                    <td>{formatLabel(l.name)}</td>
                    <td><strong>{l.value}</strong> {l.unit || ""} {l.flag && <Badge tone={l.flag === "normal" ? "ok" : "warn"}>{l.flag}</Badge>}</td>
                    <td>{l.reference_range || <span className="muted">not provided</span>}</td>
                    <td>{formatDay(l.date)}</td>
                    <td className="wrap">{l.previous ? l.previous.message : <span className="muted">no earlier value</span>}</td>
                    <td className="wrap">{l.filename}{l.page ? ` p.${l.page}` : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="Latest chest X-ray" icon={<Activity size={18} />}>
        {ov.latest_xray ? (
          <>
            <p className="muted wrap">{ov.latest_xray.filename}</p>
            <ul className="plain-list">
              {ov.latest_xray.top_scores.map((s) => <li key={s.label}>{formatLabel(s.label)}: <strong>{formatScore(s.score)}</strong></li>)}
            </ul>
            <p className="score-note">{ov.latest_xray.note}</p>
            <button type="button" className="link-button inline" onClick={() => onOpenTab("xray")}>Open X-ray details</button>
          </>
        ) : <Empty art="xray" title="No X-ray analyzed yet">Upload a chest X-ray and analyze the patient.</Empty>}
      </Card>

      <Card title="Medicine safety summary" icon={<Pill size={18} />}>
        {ov.drug_interactions.report_id ? (
          <>
            <p><strong>{ov.drug_interactions.found.length}</strong> interaction(s) found ·{" "}
              {ov.drug_interactions.no_interaction_found} with no record · {ov.drug_interactions.not_evaluated} not evaluated</p>
            <ul className="plain-list scroll-region scroll-short">
              {ov.drug_interactions.found.map((d, i) => (
                <li key={i} className="wrap">{formatLabel(d.drug_a)} + {formatLabel(d.drug_b)} {d.severity && <Badge tone="danger">{d.severity}</Badge>}</li>
              ))}
            </ul>
            <button type="button" className="link-button inline" onClick={() => onOpenTab("drugs")}>Open drug details</button>
          </>
        ) : <Empty art="pills" title="No analysis yet">Run “Analyze this patient” to check the medicines.</Empty>}
      </Card>

      <Card title="What changed recently" icon={<GitCompare size={18} />}>
        {ov.recent_changes.length === 0 ? <Empty art="timeline" title="No changes detected" /> : (
          <ul className="plain-list scroll-region scroll-short">
            {ov.recent_changes.map((c) => (
              <li key={c.change_id} className="wrap"><Badge tone="info">{formatLabel(c.change_type)}</Badge> {c.message}</li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="Recent analyses" icon={<FileText size={18} />}>
        {ov.analyses.length === 0 ? <Empty title="No analyses yet" /> : (
          <ul className="plain-list">
            {ov.analyses.map((a) => <li key={a.run_id}>{formatDate(a.created_at)} <Badge tone={a.status === "completed" ? "ok" : "muted"}>{a.status}</Badge></li>)}
          </ul>
        )}
      </Card>
    </div>
  );
}
