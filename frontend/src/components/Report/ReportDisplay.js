
import { useState } from "react";
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ClipboardList,
  Download,
  FileSearch,
  LoaderCircle,
  Microscope,
  Pill,
  ShieldCheck,
  UserRound,
} from "lucide-react";

import "./ReportDisplay.css";

export default function ReportDisplay({
  apiUrl,
  analysisStatus,
  report,
  reportError,
  isLoadingReport,
  formatDate,
  formatLabel,
  formatScore,
}) {
  const [isDownloadingPdf, setIsDownloadingPdf] = useState(false);
  const [pdfDownloadError, setPdfDownloadError] = useState("");

  const handleDownloadPdf = async () => {
    if (!report?.report_id || !apiUrl || isDownloadingPdf) return;

    setIsDownloadingPdf(true);
    setPdfDownloadError("");

    try {
      const response = await fetch(
        `${apiUrl.replace(/\/$/, "")}/reports/${encodeURIComponent(
          report.report_id
        )}/pdf`
      );

      if (!response.ok) {
        let message = "Could not download the PDF report.";

        try {
          const data = await response.json();
          message = data.detail || message;
        } catch {
          // Keep the default error message.
        }

        throw new Error(message);
      }

      const blob = await response.blob();

      if (blob.type && blob.type !== "application/pdf") {
        throw new Error("The server did not return a valid PDF file.");
      }

      const objectUrl = window.URL.createObjectURL(blob);
      const link = document.createElement("a");

      const contentDisposition =
        response.headers.get("Content-Disposition") || "";

      const filenameMatch = contentDisposition.match(
        /filename="?([^";]+)"?/i
      );

      const filename =
        filenameMatch?.[1] || `healthcare_report_${report.report_id}.pdf`;

      link.href = objectUrl;
      link.download = filename;

      document.body.appendChild(link);
      link.click();
      link.remove();

      window.URL.revokeObjectURL(objectUrl);
    } catch (error) {
      setPdfDownloadError(
        error.message || "Something went wrong while downloading the PDF."
      );
    } finally {
      setIsDownloadingPdf(false);
    }
  };

  if (analysisStatus?.status !== "completed") return null;

  return (
    <section className="form-section report-section">
      <div className="section-heading">
        <div className="section-icon patient-icon">
          <ClipboardList size={21} />
        </div>

        <div>
          <span className="section-number">04 / FINAL OUTPUT</span>
          <h3>Medical Analysis Report</h3>
          <p>
            Structured results collected from the multi-agent workflow.
          </p>
        </div>
      </div>

      {isLoadingReport && (
        <div className="report-loading">
          <LoaderCircle className="spin" size={22} />
          Loading the final report...
        </div>
      )}

      {reportError && (
        <div className="report-error">
          <AlertCircle size={18} />
          {reportError}
        </div>
      )}

      {report && (
        <div className="report-content">
          <div className="report-meta">
            <div className="report-meta-info">
              <span>
                <strong>Report ID:</strong> {report.report_id}
              </span>
              <span>
                <strong>Generated:</strong> {formatDate(report.generated_at)}
              </span>
            </div>

            <button
              type="button"
              className="download-pdf-button"
              onClick={handleDownloadPdf}
              disabled={isDownloadingPdf}
            >
              {isDownloadingPdf ? (
                <>
                  <LoaderCircle className="spin" size={17} />
                  Preparing PDF...
                </>
              ) : (
                <>
                  <Download size={17} />
                  Download PDF
                </>
              )}
            </button>
          </div>

          {pdfDownloadError && (
            <div className="report-error pdf-download-error">
              <AlertCircle size={18} />
              {pdfDownloadError}
            </div>
          )}

          <div className="report-block">
            <div className="report-block-title">
              <UserRound size={18} />
              <h4>Patient Summary</h4>
            </div>

            <p className="summary-text">
              {report.patient_summary || "No patient summary available."}
            </p>

            {report.patient_id && (
              <p className="report-detail">
                <strong>Patient ID:</strong> {report.patient_id}
              </p>
            )}
          </div>

          <div className="report-block">
            <div className="report-block-title">
              <Microscope size={18} />
              <h4>X-Ray Analysis</h4>
            </div>

            {report.xray_results?.length > 0 ? (
              report.xray_results.map((result, index) => (
                <div
                  className="result-card"
                  key={`${result.image_id}-${index}`}
                >
                  <div className="result-card-heading">
                    <strong>{result.image_id || "X-ray image"}</strong>
                    <span className={`result-status ${result.status}`}>
                      {result.status}
                    </span>
                  </div>

                  <p className="report-detail">
                    Model: {result.model_name} · {result.model_version}
                  </p>

                  {result.labels?.length > 0 && (
                    <div className="score-list">
                      {[...result.labels]
                        .sort((a, b) => b.score - a.score)
                        .slice(0, 10)
                        .map((item) => (
                          <div className="score-row" key={item.label}>
                            <div className="score-label">
                              <span>{formatLabel(item.label)}</span>
                              <strong>{formatScore(item.score)}</strong>
                            </div>

                            <div className="score-track">
                              <div
                                className="score-fill"
                                style={{
                                  width: `${Math.max(
                                    0,
                                    Math.min(item.score * 100, 100)
                                  )}%`,
                                }}
                              />
                            </div>
                          </div>
                        ))}
                    </div>
                  )}

                  {result.predicted_label && (
                    <p className="report-detail">
                      Predicted label: {formatLabel(result.predicted_label)}
                    </p>
                  )}

                  {result.limitations?.length > 0 && (
                    <div className="finding-group">
                      <strong>Model Limitations</strong>
                      {result.limitations.map((item, itemIndex) => (
                        <span key={itemIndex}>{item}</span>
                      ))}
                    </div>
                  )}
                </div>
              ))
            ) : (
              <p className="empty-result">No X-ray results available.</p>
            )}

            <p className="score-note">
              Showing the top 10 model scores. These values are model scores,
              not confirmed diagnoses or calibrated clinical probabilities.
            </p>
          </div>

          <div className="report-block">
            <div className="report-block-title">
              <FileSearch size={18} />
              <h4>Document Findings</h4>
            </div>

            {report.document_findings?.length > 0 ? (
              report.document_findings.map((document, index) => (
                <div
                  className="result-card"
                  key={`${document.document_id}-${index}`}
                >
                  <strong>{document.filename || "Medical document"}</strong>

                  <p className="report-detail">
                    Extraction status: {document.status || "Not available"}
                  </p>

                  {document.patient_id && (
                    <p className="report-detail">
                      Patient ID found in document: {document.patient_id.value}
                      {document.patient_id.is_uncertain ? " (uncertain)" : ""}
                    </p>
                  )}

                  {document.medications?.length > 0 && (
                    <div className="finding-group">
                      <strong>Medications</strong>
                      {document.medications.map((item, itemIndex) => (
                        <span key={`${item.value}-${itemIndex}`}>
                          {item.value}
                          {item.source_page ? ` · Page ${item.source_page}` : ""}
                        </span>
                      ))}
                    </div>
                  )}

                  {document.conditions?.length > 0 && (
                    <div className="finding-group">
                      <strong>Medical Conditions</strong>
                      {document.conditions.map((item, itemIndex) => (
                        <span key={`${item.value}-${itemIndex}`}>
                          {formatLabel(item.value)}
                        </span>
                      ))}
                    </div>
                  )}

                  {document.lab_values?.length > 0 && (
                    <div className="finding-group">
                      <strong>Laboratory Results</strong>
                      {document.lab_values.map((item, itemIndex) => (
                        <span key={`${item.name}-${itemIndex}`}>
                          {formatLabel(item.name)}: {item.value}{" "}
                          {item.unit || ""}
                        </span>
                      ))}
                    </div>
                  )}

                  {document.uncertain_fields?.length > 0 && (
                    <div className="finding-warning">
                      <AlertTriangle size={16} />
                      Some extracted fields need verification.
                    </div>
                  )}
                </div>
              ))
            ) : (
              <p className="empty-result">
                No document findings available.
              </p>
            )}
          </div>

          <div className="report-block">
            <div className="report-block-title">
              <Pill size={18} />
              <h4>Drug Interactions</h4>
            </div>

            {report.drug_interactions?.length > 0 ? (
              report.drug_interactions.map((interaction, index) => (
                <div className="result-card" key={index}>
                  <strong>
                    {formatLabel(interaction.drug_a)} +{" "}
                    {formatLabel(interaction.drug_b)}
                  </strong>

                  <span
                    className={`interaction-status ${interaction.evaluation_status}`}
                  >
                    {formatLabel(interaction.evaluation_status)}
                  </span>

                  <p className="report-detail">
                    {interaction.description ||
                      "No additional description available."}
                  </p>

                  {interaction.severity && (
                    <p className="report-detail">
                      Severity: {formatLabel(interaction.severity)}
                    </p>
                  )}
                </div>
              ))
            ) : (
              <p className="empty-result">
                No drug interaction results available.
              </p>
            )}
          </div>

          <div className="report-block">
            <div className="report-block-title">
              <ShieldCheck size={18} />
              <h4>Medical Evidence</h4>
            </div>

            {report.medical_evidence?.length > 0 ? (
              <pre className="evidence-content">
                {JSON.stringify(report.medical_evidence, null, 2)}
              </pre>
            ) : (
              <p className="empty-result">
                No medical evidence was returned for this analysis.
              </p>
            )}
          </div>

          <div className="report-block">
            <div className="report-block-title">
              <Activity size={18} />
              <h4>Agent Execution Details</h4>
            </div>

            {report.agent_statuses?.length > 0 ? (
              <div className="agent-details">
                {report.agent_statuses.map((agent) => (
                  <div className="agent-detail-row" key={agent.agent_name}>
                    <div>
                      <strong>{formatLabel(agent.agent_name)}</strong>

                      {agent.execution_time_seconds != null && (
                        <p>
                          Execution time:{" "}
                          {agent.execution_time_seconds.toFixed(3)} seconds
                        </p>
                      )}

                      {agent.error && <p>{agent.error}</p>}
                    </div>

                    <span className={`result-status ${agent.status}`}>
                      {agent.status}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="empty-result">
                No agent execution details available.
              </p>
            )}
          </div>

          {(report.limitations?.length > 0 || report.disclaimer) && (
            <div className="report-warning">
              <div className="report-block-title">
                <AlertTriangle size={18} />
                <h4>Limitations & Disclaimer</h4>
              </div>

              {report.limitations?.map((limitation, index) => (
                <p key={index}>• {limitation}</p>
              ))}

              {report.disclaimer && (
                <p className="disclaimer-text">{report.disclaimer}</p>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
