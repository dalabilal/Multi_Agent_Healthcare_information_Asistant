import { useState } from "react";
import {
  Activity, AlertCircle, AlertTriangle, ClipboardList, Download, FileSearch,
  FileText, GitCompare, LoaderCircle, Microscope, Pill, ShieldCheck, Sparkles, UserRound,
} from "lucide-react";

import { api } from "../../services/api";
import { formatDate, formatLabel } from "../../utils/format";
import { Badge } from "../common/Common";
import DrugList from "../Analysis/DrugList";
import XrayPanel from "../Analysis/XrayPanel";
import "./ReportDisplay.css";

function Block({ icon, title, children }) {
  return (
    <div className="report-block">
      <div className="report-block-title">{icon}<h4>{title}</h4></div>
      {children}
    </div>
  );
}

export default function ReportDisplay({ report, changes }) {
  const [downloading, setDownloading] = useState(false);
  const [pdfError, setPdfError] = useState("");

  const download = async () => {
    if (!report?.report_id || downloading) return;
    setDownloading(true);
    setPdfError("");
    try {
      const { blob, filename } = await api.downloadReportPdf(report.report_id);
      const objectUrl = window.URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(objectUrl);
    } catch (e) {
      setPdfError(e.message || "Something went wrong while downloading the PDF.");
    } finally {
      setDownloading(false);
    }
  };

  if (!report) return null;
  const changeList = changes?.length ? changes : report.changes || [];

  return (
    <section className="form-section report-section" aria-label="Analysis report">
      <div className="section-heading">
        <div className="section-icon patient-icon"><ClipboardList size={21} /></div>
        <div>
          <span className="section-number">ANALYSIS REPORT</span>
          <h3>Medical Analysis Report</h3>
          <p>Structured results collected from the multi-agent workflow.</p>
        </div>
      </div>

      <div className="report-content">
        <div className="report-meta">
          <div className="report-meta-info">
            <span><strong>Report ID:</strong> {report.report_id}</span>
            {report.run_id && <span><strong>Run:</strong> {report.run_id}</span>}
            <span><strong>Generated:</strong> {formatDate(report.generated_at)}</span>
          </div>
          <button type="button" className="download-pdf-button" onClick={download} disabled={downloading}>
            {downloading ? <><LoaderCircle className="spin" size={17} />Preparing PDF...</> : <><Download size={17} />Download PDF</>}
          </button>
        </div>
        {pdfError && <div className="report-error pdf-download-error" role="alert"><AlertCircle size={18} />{pdfError}</div>}

        {report.alerts?.length > 0 && (
          <div className="report-warning" aria-label="Alerts">
            <div className="report-block-title"><AlertTriangle size={18} /><h4>Alerts</h4></div>
            {report.alerts.map((a, i) => <p key={i}>• {a}</p>)}
          </div>
        )}

        <Block icon={<Sparkles size={18} />} title="Report Overview">
          <p className="summary-text">{report.report_summary || report.patient_summary || "No report overview available."}</p>
          <p className="report-detail">Generated from the available report data; review the detailed findings and limitations below.</p>
        </Block>

        <Block icon={<UserRound size={18} />} title="Patient Summary">
          <p className="summary-text">{report.patient_summary || "No patient summary available."}</p>
          {report.patient_id && <p className="report-detail"><strong>Patient ID:</strong> {report.patient_id}</p>}
        </Block>

        {report.input_files?.length > 0 && (
          <Block icon={<FileText size={18} />} title="Files analyzed">
            <ul className="plain-list scroll-region scroll-short">
              {report.input_files.map((f) => (
                <li key={f.file_id} className="wrap">
                  {f.filename} <Badge tone="muted">{f.kind === "xray" ? "X-ray" : "Document"}</Badge>
                  {f.identity_status && f.kind === "document" && <Badge tone="muted">{formatLabel(f.identity_status)}</Badge>}
                </li>
              ))}
            </ul>
          </Block>
        )}

        {changeList.length > 0 && (
          <Block icon={<GitCompare size={18} />} title="Changes since earlier information">
            <ul className="plain-list scroll-region scroll-short">
              {changeList.map((c, i) => (
                <li key={c.change_id || i} className="wrap">
                  <Badge tone="info">{formatLabel(c.change_type)}</Badge> {c.message}
                  {c.status && <Badge tone="muted">{c.status}</Badge>}
                </li>
              ))}
            </ul>
          </Block>
        )}

        <Block icon={<Microscope size={18} />} title="X-Ray Analysis">
          <XrayPanel xrayResults={report.xray_results} runId={report.run_id} />
        </Block>

        <Block icon={<FileSearch size={18} />} title="Document Findings">
          {report.document_findings?.length > 0 ? (
            <div className="scroll-region">
              {report.document_findings.map((d, i) => (
                <div className="result-card" key={`${d.document_id}-${i}`}>
                  <strong className="wrap">{d.filename || "Medical document"}</strong>
                  <p className="report-detail">
                    Extraction status: {d.status || "n/a"}
                    {d.ocr_used ? ` · OCR used${d.ocr_confidence != null ? ` (confidence ${(d.ocr_confidence * 100).toFixed(0)}%)` : ""}` : ""}
                  </p>
                  {d.patient_id && (
                    <p className="report-detail">Patient ID found in document: {d.patient_id.value}{d.patient_id.is_uncertain ? " (uncertain)" : ""}</p>
                  )}
                  {d.medications?.length > 0 && (
                    <div className="finding-group"><strong>Medications</strong>
                      {d.medications.map((m, j) => (
                        <span key={j}>
                          {m.value}{m.status === "discontinued" ? " (discontinued)" : ""}{m.source_page ? ` · p.${m.source_page}` : ""}
                        </span>
                      ))}
                    </div>
                  )}
                  {d.conditions?.length > 0 && (
                    <div className="finding-group"><strong>Medical Conditions</strong>
                      {d.conditions.map((c, j) => <span key={j}>{formatLabel(c.value)}</span>)}
                    </div>
                  )}
                  {d.lab_values?.length > 0 && (
                    <div className="finding-group"><strong>Laboratory Results</strong>
                      {d.lab_values.map((l, j) => (
                        <span key={j}>
                          {formatLabel(l.name)}: {l.value} {l.unit || ""}
                          {l.reference_range ? ` (ref ${l.reference_range}${l.flag ? `, ${l.flag}` : ""})` : ""}
                        </span>
                      ))}
                    </div>
                  )}
                  {d.ignored_items?.length > 0 && (
                    <div className="finding-group"><strong>Ignored (not medications)</strong>
                      {d.ignored_items.map((x, j) => <span key={j}>{x}</span>)}
                    </div>
                  )}
                  {d.uncertain_fields?.length > 0 && (
                    <div className="finding-warning"><AlertTriangle size={16} />Some extracted fields need verification.</div>
                  )}
                </div>
              ))}
            </div>
          ) : <p className="empty-result">No document findings available.</p>}
        </Block>

        <Block icon={<Pill size={18} />} title="Drug Interactions">
          <DrugList interactions={report.drug_interactions} />
        </Block>

        <Block icon={<ShieldCheck size={18} />} title="Medical Evidence">
          {report.medical_evidence?.length > 0 ? (
            <div className="evidence-scroll-container">
              <div className="evidence-list">
                {report.medical_evidence.map((ev, i) => (
                  <article key={i} className={`evidence-card ${ev.is_supported ? "evidence-supported" : "evidence-unsupported"}`}>
                    <div className="evidence-card-header">
                      <span className={`evidence-status ${ev.is_supported ? "supported" : "unsupported"}`}>
                        {ev.is_supported ? "Supported" : "Not Supported"}
                      </span>
                    </div>
                    <div className="evidence-claim"><span className="evidence-field-label">Claim</span><p>{ev.claim}</p></div>
                    {ev.explanation && <div className="evidence-explanation"><span className="evidence-field-label">Explanation</span><p>{ev.explanation}</p></div>}
                    {ev.sources?.map((s, j) => (
                      <div className="evidence-source" key={j}>
                        <div className="evidence-source-meta">
                          <span>{formatLabel(s.source_type)}</span>
                          {s.page_number != null && <span>Page {s.page_number}</span>}
                        </div>
                        {s.excerpt && <blockquote>"{s.excerpt}"</blockquote>}
                      </div>
                    ))}
                  </article>
                ))}
              </div>
            </div>
          ) : <p className="empty-result">No medical evidence was returned for this analysis.</p>}
        </Block>

        <Block icon={<Activity size={18} />} title="Agent Execution Details">
          {report.agent_statuses?.length > 0 ? (
            <div className="agent-details scroll-region scroll-short">
              {report.agent_statuses.map((a) => (
                <div className="agent-detail-row" key={a.agent_name}>
                  <div>
                    <strong>{formatLabel(a.agent_name)}</strong>
                    {a.execution_time_seconds != null && <p>Execution time: {a.execution_time_seconds.toFixed(3)} seconds</p>}
                    {a.error && <p>{a.error}</p>}
                  </div>
                  <span className={`result-status ${a.status}`}>{a.status}</span>
                </div>
              ))}
            </div>
          ) : <p className="empty-result">No agent execution details available.</p>}
        </Block>

        {(report.limitations?.length > 0 || report.disclaimer) && (
          <div className="report-warning">
            <div className="report-block-title"><AlertTriangle size={18} /><h4>Limitations &amp; Disclaimer</h4></div>
            {report.limitations?.map((l, i) => <p key={i}>• {l}</p>)}
            {report.disclaimer && <p className="disclaimer-text">{report.disclaimer}</p>}
          </div>
        )}
      </div>
    </section>
  );
}
