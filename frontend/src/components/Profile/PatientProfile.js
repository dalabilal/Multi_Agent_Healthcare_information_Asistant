import { useCallback, useEffect, useState } from "react";
import {
  Activity, ArrowLeft, Clock, FileText, GitCompare, History, LayoutDashboard,
  Pill, Play, ShieldCheck, Sprout, Trash2, X,
} from "lucide-react";
import { api } from "../../services/api";
import useAsync from "../../utils/useAsync";
import { avatarColor, initials } from "../../utils/format";
import { ErrorBox, Loading } from "../common/Common";
import OverviewTab from "./OverviewTab";
import TimelineView from "../Timeline/TimelineView";
import FilesTab from "./FilesTab";
import AnalysesTab from "./AnalysesTab";
import XrayTab from "./XrayTab";
import DrugsTab from "./DrugsTab";
import EvidenceTab from "./EvidenceTab";
import ChangesTab from "./ChangesTab";
import FloatingChat from "../Chat/FloatingChat";
import SourceModal from "./SourceModal";

export const TABS = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "timeline", label: "Timeline", icon: Clock },
  { id: "files", label: "Files", icon: FileText },
  { id: "analyses", label: "Analyses", icon: History },
  { id: "xray", label: "Chest X-ray", icon: Activity },
  { id: "drugs", label: "Medicine safety", icon: Pill },
  { id: "evidence", label: "Evidence", icon: ShieldCheck },
  { id: "changes", label: "What changed?", icon: GitCompare },
];


export default function PatientProfile({ patientId, onBack, onDeleted }) {
  const patient = useAsync(() => api.getPatient(patientId), [patientId]);
  const [tab, setTab] = useState("overview");
  const [version, setVersion] = useState(0); // bump to refresh derived views
  const [source, setSource] = useState(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleteError, setDeleteError] = useState(null);
  const [hintDismissed, setHintDismissed] = useState(false);
  const files = useAsync(() => api.listFiles(patientId), [patientId, version]);

  const runs = useAsync(() => api.listAnalyses(patientId), [patientId]);
  const [selectedRunId, setSelectedRunId] = useState(null);
  const detail = useAsync(
    () => (selectedRunId ? api.getAnalysis(patientId, selectedRunId) : Promise.resolve(null)),
    [patientId, selectedRunId],
  );

  // Default to the newest completed analysis.
  useEffect(() => {
    if (selectedRunId || !runs.data) return;
    const latest = [...runs.data]
      .filter((r) => r.status === "completed")
      .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)))[0];
    if (latest) setSelectedRunId(latest.run_id);
  }, [runs.data, selectedRunId]);

  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  const analysis = { runs, selectedRunId, setSelectedRunId, detail };

  const remove = async () => {
    try {
      await api.deletePatient(patientId);
      onDeleted();
    } catch (e) {
      setDeleteError(e);
    }
  };

  if (patient.loading && !patient.data) return <Loading text="Loading patient…" />;
  if (patient.error) {
    return (
      <div>
        <button type="button" className="link-button" onClick={onBack}><ArrowLeft size={16} /> Back to patients</button>
        <ErrorBox error={patient.error} onRetry={patient.reload} />
      </div>
    );
  }
  const p = patient.data;

  return (
    <div className="profile">
      <button type="button" className="link-button" onClick={onBack}>
        <ArrowLeft size={16} /> Back to patients
      </button>

      <header className="profile-head">
        <span className="avatar avatar-lg" style={{ background: avatarColor(p.patient_id) }} aria-hidden="true">{initials(p.full_name)}</span>
        <div className="profile-head-main">
          <h2 className="wrap">{p.full_name || "Unnamed patient"}</h2>
          <p className="muted">
            Patient ID <code>{p.patient_id}</code>
            {p.age != null ? ` · ${p.age} years` : ""}{p.sex ? ` · ${p.sex}` : ""}
          </p>
        </div>
        <div className="inline-actions">
          <button type="button" className="btn btn-primary btn-analyze" onClick={() => setTab("analyses")}>
            <Play size={16} /> Analyze this patient
          </button>
          {confirmDelete ? (
            <>
              <span className="muted">Delete this patient and all their data?</span>
              <button type="button" className="btn btn-small btn-danger" onClick={remove}>Delete permanently</button>
              <button type="button" className="btn btn-small btn-ghost" onClick={() => setConfirmDelete(false)}>Cancel</button>
            </>
          ) : (
            <button type="button" className="btn btn-small btn-ghost" onClick={() => setConfirmDelete(true)}>
              <Trash2 size={14} /> Delete patient
            </button>
          )}
        </div>
      </header>
      <ErrorBox error={deleteError} />

      <nav className="tabs" role="tablist" aria-label="Patient sections">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} type="button" role="tab" id={`tab-${id}`} aria-selected={tab === id}
            aria-controls="tab-panel" className={`tab ${tab === id ? "active" : ""}`} onClick={() => setTab(id)}>
            <Icon size={15} />{label}
          </button>
        ))}
      </nav>

      {files.data && files.data.length === 0 && !hintDismissed && (
        <div className="new-patient-hint" role="note">
          <Sprout size={16} aria-hidden="true" />
          <span><strong>New patient</strong> — next step: upload a report or chest X-ray so their information appears here.</span>
          {tab !== "files" && (
            <button type="button" className="btn btn-small btn-ghost" onClick={() => setTab("files")}>Go to Files</button>
          )}
          <button type="button" className="hint-close" aria-label="Dismiss this tip" onClick={() => setHintDismissed(true)}><X size={14} /></button>
        </div>
      )}

      <div id="tab-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="tab-panel">
        {tab === "overview" && (
          <OverviewTab patientId={patientId} version={version} onOpenTab={setTab}
            onPatientUpdated={(u) => { patient.setData(u); refresh(); }} />
        )}
        {tab === "timeline" && <TimelineView patientId={patientId} version={version} />}
        {tab === "files" && <FilesTab patientId={patientId} onChanged={refresh} />}
        {tab === "analyses" && (
          <AnalysesTab patientId={patientId} analysis={analysis} onGoToFiles={() => setTab("files")}
            onDataChanged={() => { refresh(); detail.reload({ silent: true }); }} />
        )}
        {tab === "xray" && <XrayTab analysis={analysis} />}
        {tab === "drugs" && <DrugsTab analysis={analysis} />}
        {tab === "evidence" && <EvidenceTab patientId={patientId} version={version} onViewSource={setSource} />}
        {tab === "changes" && (
          <ChangesTab patientId={patientId} version={version}
            onResolved={() => { refresh(); patient.reload({ silent: true }); }} />
        )}
      </div>

      <FloatingChat patientId={patientId} patientName={p.full_name} onViewSource={setSource} />

      {source && <SourceModal patientId={patientId} source={source} onClose={() => setSource(null)} />}
    </div>
  );
}
