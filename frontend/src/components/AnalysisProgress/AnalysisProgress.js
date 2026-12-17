import { AlertCircle, CheckCircle2, LoaderCircle } from "lucide-react";
import "./AnalysisProgress.css";

function AgentList({ agents, title, type }) {
  if (!agents?.length) return null;
  return <div className={`agent-list ${type}`}><strong>{title}</strong>{agents.map((agent) => <span key={agent}>{agent.replaceAll("_", " ")}</span>)}</div>;
}

export default function AnalysisProgress({ analysisStatus, runId }) {
  if (!analysisStatus) return null;
  return (
        <section className="form-section analysis-results">
            <div className="section-heading">
              <div className="section-icon patient-icon">
                {analysisStatus.status === "completed" ? (
                  <CheckCircle2 size={20} />
                ) : analysisStatus.status === "failed" ? (
                  <AlertCircle size={20} />
                ) : (
                  <LoaderCircle size={20} className="spin" />
                )}
              </div>

              <div>
                <span className="section-number">03 / WORKFLOW</span>
                <h3>Analysis Progress</h3>
                <p>
                  Current status:{" "}
                  <strong>{analysisStatus.status}</strong>
                </p>
              </div>
            </div>

            <div className="analysis-info">
              <p>
                <strong>Run ID:</strong> {analysisStatus.run_id || runId}
              </p>

              {analysisStatus.patient_id && (
                <p>
                  <strong>Patient ID:</strong>{" "}
                  {analysisStatus.patient_id}
                </p>
              )}

              {analysisStatus.report_id && (
                <p>
                  <strong>Report ID:</strong>{" "}
                  {analysisStatus.report_id}
                </p>
              )}
            </div>

            <AgentList agents={analysisStatus.completed_agents} title="Completed Agents" type="agent-completed" />

            <AgentList agents={analysisStatus.skipped_agents} title="Skipped Agents" type="agent-skipped" />

            <AgentList agents={analysisStatus.failed_agents} title="Failed Agents" type="agent-failed" />
        </section>
  );
}
