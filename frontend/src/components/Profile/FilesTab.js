import { useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, ExternalLink, FileImage, FileText, Image as ImageIcon, LoaderCircle, ShieldCheck, Trash2, UploadCloud, XCircle } from "lucide-react";
import { api, urls } from "../../services/api";
import useAsync from "../../utils/useAsync";
import { checkUploadFile, formatBytes, formatDate } from "../../utils/format";
import { Badge, Card, Empty, ErrorBox, IdentityBadge, Loading } from "../common/Common";

export function WarningList({ warnings }) {
  if (!warnings?.length) return null;
  return (
    <ul className="warning-list" aria-label="Validation warnings">
      {warnings.map((w, i) => (
        <li key={`${w.code}-${i}`} className={`warn warn-${w.blocking ? "blocking" : w.severity}`}>
          <AlertTriangle size={14} />
          <span>
            {w.blocking && <strong>Blocks analysis: </strong>}
            {w.message}
          </span>
        </li>
      ))}
    </ul>
  );
}

const CARDS = {
  xray: {
    tag: "IMAGE", title: "Chest X-ray", text: "Upload a chest X-ray image for analysis.", action: "Choose image",
    hint: "PNG or JPG · Max 10 MB", accept: ".png,.jpg,.jpeg,image/png,image/jpeg", testId: "xray-input",
    iconClass: "xray-upload-icon", Icon: FileImage, match: /\.(png|jpe?g)$/i,
  },
  report: {
    tag: "DOCUMENT", title: "Medical PDF Report", text: "Upload an existing medical report.", action: "Choose PDF",
    hint: "PDF only · Max 10 MB", accept: ".pdf,application/pdf", testId: "report-input",
    iconClass: "pdf-upload-icon", Icon: FileText, match: /\.pdf$/i,
  },
};

function UploadCard({ kind, busy, results, onFiles }) {
  const cfg = CARDS[kind];
  const inputRef = useRef(null);
  const [drag, setDrag] = useState(false);
  const { Icon } = cfg;
  const drop = (event) => {
    event.preventDefault();
    setDrag(false);
    onFiles(kind, Array.from(event.dataTransfer?.files || []));
  };
  return (
    <div className={`upload-card ${drag ? "is-drag" : ""}`}
      onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={drop}
      data-testid={`upload-card-${kind}`}>
      <div className="upload-card-top">
        <div className={`upload-icon ${cfg.iconClass}`}><Icon size={23} /></div>
        <span className="file-type">{cfg.tag}</span>
      </div>
      <h4>{cfg.title}</h4>
      <p>{cfg.text} Or drop files here.</p>
      <button type="button" className="upload-action" disabled={busy} onClick={() => inputRef.current?.click()}>
        {busy ? <LoaderCircle className="spin" size={17} /> : <UploadCloud size={17} />}
        {busy ? "Uploading & checking…" : cfg.action}
      </button>
      <input ref={inputRef} className="hidden-file-input" type="file" multiple hidden data-testid={cfg.testId}
        accept={cfg.accept} aria-label={cfg.title}
        onChange={(e) => { const chosen = Array.from(e.target.files || []); e.target.value = ""; onFiles(kind, chosen); }} />
      {results.length > 0 && (
        <ul className="upload-results scroll-region scroll-short" aria-label={`${cfg.title} upload results`}>
          {results.map((u, i) => (
            <li key={`${u.name}-${i}`} className={`selected-file ${u.error ? "upload-fail" : "upload-ok"}`}>
              {u.error ? <XCircle size={17} /> : <CheckCircle2 size={17} />}
              <div>
                <strong>{u.name}</strong>
                {u.error ? (
                  <small role="alert">Rejected: {u.error}</small>
                ) : (
                  <>
                    <small>
                      Saved as {u.saved.kind === "xray" ? "chest X-ray" : "document"}.
                      {u.saved.warnings.length === 0 && " No problems found."}
                    </small>
                    <WarningList warnings={u.saved.warnings} />
                  </>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <span className="file-hint">{cfg.hint}</span>
    </div>
  );
}

export default function FilesTab({ patientId, onChanged }) {
  const { data: files, error, loading, reload } = useAsync(() => api.listFiles(patientId), [patientId]);
  const [uploads, setUploads] = useState({ xray: [], report: [] });
  const [busyKind, setBusyKind] = useState(null);
  const [rowError, setRowError] = useState({});
  const [confirmDelete, setConfirmDelete] = useState(null);
  const [busyFile, setBusyFile] = useState(null);

  const handleFiles = async (kind, chosen) => {
    if (!chosen.length) return;
    setBusyKind(kind);
    const results = [];
    for (const file of chosen) {
      const problem = checkUploadFile(file) || (CARDS[kind].match.test(file.name) ? null
        : `"${file.name}" is not the right type for this box. ${kind === "xray" ? "Use a PNG or JPG image here." : "Use a PDF here."}`);
      if (problem) {
        results.push({ name: file.name, error: problem });
        continue;
      }
      try {
        results.push({ name: file.name, saved: await api.uploadFile(patientId, file) });
      } catch (e) {
        results.push({ name: file.name, error: e.message });
      }
    }
    setUploads((u) => ({ ...u, [kind]: results }));
    setBusyKind(null);
    await reload({ silent: true });
    onChanged?.();
  };

  const act = async (fileId, fn) => {
    setBusyFile(fileId);
    setRowError((r) => ({ ...r, [fileId]: null }));
    try {
      await fn();
      setConfirmDelete(null);
      await reload({ silent: true });
      onChanged?.();
    } catch (e) {
      setRowError((r) => ({ ...r, [fileId]: e.message }));
    } finally {
      setBusyFile(null);
    }
  };

  return (
    <div className="stack">
      <section className="upload-section" aria-label="Upload files">
        <div className="upload-grid">
          <UploadCard kind="xray" busy={busyKind === "xray"} results={uploads.xray} onFiles={handleFiles} />
          <UploadCard kind="report" busy={busyKind === "report"} results={uploads.report} onFiles={handleFiles} />
        </div>
        <p className="muted upload-note"><ShieldCheck size={14} /> Files are saved to this patient only. If a report shows a different Patient ID, we will warn you and
          pause the analysis until you review it — the file never moves to another patient.</p>
      </section>

      <Card title={`Uploaded files${files ? ` (${files.length})` : ""}`} icon={<FileText size={18} />}>
        {loading && !files && <Loading text="Loading files…" />}
        <ErrorBox error={error} onRetry={reload} />
        {files && files.length === 0 && (
          <Empty art="documents" title="No files uploaded yet">Choose an X-ray image or a PDF report above to begin.</Empty>
        )}
        {files && files.length > 0 && (
          <ul className="file-list scroll-region" aria-label="Patient files">
            {files.map((f) => (
              <li key={f.file_id} className="file-row">
                <div className="file-main">
                  <span className="file-icon">
                    {f.kind === "xray" ? <ImageIcon size={18} /> : <FileText size={18} />}
                  </span>
                  <div className="file-info">
                    <strong className="wrap">{f.filename}</strong>
                    <small>
                      {f.kind === "xray" ? "Chest X-ray" : "Document"} · {formatBytes(f.size_bytes)} ·{" "}
                      uploaded {formatDate(f.uploaded_at)}
                      {f.page_count ? ` · ${f.page_count} page${f.page_count > 1 ? "s" : ""}` : ""}
                    </small>
                    {f.kind === "document" && (
                      <div className="badge-row">
                        <IdentityBadge status={f.identity_status} />
                        {f.document_patient_id && (
                          <Badge tone="muted">ID in document: {f.document_patient_id}</Badge>
                        )}
                        {f.exam_date && <Badge tone="muted">Exam date {f.exam_date}</Badge>}
                      </div>
                    )}
                  </div>
                </div>

                <WarningList warnings={f.warnings} />

                {f.identity_status === "conflict" && (
                  <div className="state-box state-warning">
                    <AlertTriangle size={16} />
                    <div>
                      <p>
                        This document names a different patient ID (<code>{f.document_patient_id}</code>).
                        Analysis is blocked until you review it. The file stays linked to this patient.
                      </p>
                      <button type="button" className="btn btn-small btn-primary" disabled={busyFile === f.file_id}
                        onClick={() => act(f.file_id, () => api.acknowledgeIdentity(patientId, f.file_id))}>
                        <ShieldCheck size={14} /> Confirm this document belongs to this patient
                      </button>
                    </div>
                  </div>
                )}

                <div className="inline-actions">
                  <a className="btn btn-small btn-ghost" href={urls.fileContent(patientId, f.file_id)}
                    target="_blank" rel="noreferrer">
                    <ExternalLink size={14} /> Open original
                  </a>
                  {confirmDelete === f.file_id ? (
                    <>
                      <button type="button" className="btn btn-small btn-danger" disabled={busyFile === f.file_id}
                        onClick={() => act(f.file_id, () => api.deleteFile(patientId, f.file_id))}>
                        Confirm delete
                      </button>
                      <button type="button" className="btn btn-small btn-ghost" onClick={() => setConfirmDelete(null)}>
                        Keep
                      </button>
                    </>
                  ) : (
                    <button type="button" className="btn btn-small btn-ghost"
                      aria-label={`Delete ${f.filename}`} onClick={() => setConfirmDelete(f.file_id)}>
                      <Trash2 size={14} /> Delete
                    </button>
                  )}
                </div>
                {rowError[f.file_id] && <p className="form-error" role="alert">{rowError[f.file_id]}</p>}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
