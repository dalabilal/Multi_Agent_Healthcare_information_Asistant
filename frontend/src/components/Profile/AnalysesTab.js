import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, CircleDashed, History, LoaderCircle, Play, XCircle } from "lucide-react";
import { api } from "../../services/api";
import { formatDate, formatLabel } from "../../utils/format";
import { Badge, Card, Empty, ErrorBox, Loading } from "../common/Common";
import ReportDisplay from "../Report/ReportDisplay";
import { WarningList } from "./FilesTab";

const STATUS_TONE = { completed: "ok", failed: "danger", running: "info", pending: "muted", skipped: "muted" };

export function AgentSteps({ agents, label = "Agent execution" }) {
  if (!agents?.length) return <p className="muted">No agent activity recorded yet.</p>;
  return (
    <ol className="agent-steps" aria-label={label}>
      {agents.map((a) => (
        <li key={a.agent_name} className={`agent-step agent-${a.status}`}>
          <span className="agent-icon">
            {a.status === "completed" ? <CheckCircle2 size={16} /> :
              a.status === "failed" ? <XCircle size={16} /> :
                a.status === "running" ? <LoaderCircle className="spin" size={16} /> :
                  <CircleDashed size={16} />}
          </span>
          <span className="agent-name">{formatLabel(a.agent_name)}</span>
          <Badge tone={STATUS_TONE[a.status] || "muted"}>{a.status}</Badge>
          {a.duration_seconds != null && <small>{Number(a.duration_seconds).toFixed(2)} s</small>}
          {a.detail && <small className="wrap agent-detail">{a.detail}</small>}
        </li>
      ))}
    </ol>
  );
}

function ProgressBar({ agents }) {
  const total = agents?.length || 0;
  const done = (agents || []).filter((a) => ["completed", "skipped", "failed"].includes(a.status)).length;
  const pct = total ? Math.round((done / total) * 100) : 5;
  return (
    <div className="progress-wrap">
      <div className="progress-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Analysis progress">
        <span style={{ width: `${pct}%` }} />
      </div>
      <small className="muted">{total ? `${done} of ${total} steps finished` : "Getting started…"}</small>
    </div>
  );
}

function RunProgress({ runId, onFinished }) {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState(null);
  const finished = useRef(onFinished);
  finished.current = onFinished;

  useEffect(() => {
    let alive = true;
    let timer;
    const tick = async () => {
      try {
        const s = await api.runStatus(runId);
        if (!alive) return;
        setStatus(s);
        if (s.status === "completed" || s.status === "failed") {
          finished.current?.(s);
          return;
        }
      } catch (e) {
        if (!alive) return;
        setError(e);
      }
      timer = setTimeout(tick, 1500);
    };
    tick();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [runId]);

  return (
    <Card title="Analysis in progress" icon={<LoaderCircle className="spin" size={18} />} className="progress-card">
      <p className="muted">Run {runId} · status: {status?.status || "starting"}</p>
      <ProgressBar agents={status?.agents} />
      <ErrorBox error={error} />
      <AgentSteps agents={status?.agents} label="Live agent status" />
    </Card>
  );
}

export default function AnalysesTab({ patientId, analysis, onGoToFiles, onDataChanged }) {
  const { runs, selectedRunId, setSelectedRunId, detail } = analysis;
  const [review, setReview] = useState(null); // { loading, error, result }
  const [starting, setStarting] = useState(false);
  const [activeRun, setActiveRun] = useState(null);
  const [failure, setFailure] = useState(null);

  // Resume progress display for a run that was still going when the page loaded.
  const unfinished = (runs.data || []).find((r) => r.status === "pending" || r.status === "running");
  useEffect(() => {
    if (unfinished && !activeRun) setActiveRun(unfinished.run_id);
  }, [unfinished, activeRun]);

  const openReview = async () => {
    setReview({ loading: true });
    try {
      setReview({ result: await api.validateAnalysis(patientId) });
    } catch (e) {
      setReview({ error: e });
    }
  };

  const start = async () => {
    setStarting(true);
    try {
      const started = await api.startAnalysis(patientId);
      setReview(null);
      setFailure(null);
      setActiveRun(started.run_id);
    } catch (e) {
      setReview((r) => ({ ...r, error: e }));
    } finally {
      setStarting(false);
    }
  };

  const finished = useCallback(async (status) => {
    await runs.reload({ silent: true });
    if (status.status === "completed") setSelectedRunId(status.run_id);
    else setFailure(status);
    setActiveRun(null);
    onDataChanged?.();
  }, [runs, setSelectedRunId, onDataChanged]);

  const result = review?.result;
  const sorted = [...(runs.data || [])].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));

  return (
    <div className="stack">
      <Card title="Analyze this patient" icon={<Play size={18} />}>
        <p className="muted">
          We read the uploaded reports, look at the chest X-ray and check the medicines. Every analysis is saved as a new entry — earlier ones are never overwritten.
        </p>
        <button type="button" className="btn btn-primary" onClick={openReview}
          disabled={review?.loading || !!activeRun}>
          {review?.loading ? <LoaderCircle className="spin" size={16} /> : <Play size={16} />}
          Run analysis
        </button>

        {review?.error && <ErrorBox error={review.error} />}
        {result && (
          <div className="review-panel" aria-label="Pre-analysis review">
            <h4>Quick check before we start</h4>
            {result.files_to_analyze.length > 0 ? (
              <>
                <p>Files that will be analyzed:</p>
                <ul className="plain-list">
                  {result.files_to_analyze.map((f) => (
                    <li key={f.file_id} className="wrap">
                      {f.filename} <Badge tone="muted">{f.kind === "xray" ? "X-ray" : "Document"}</Badge>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="muted">No uploaded files will be analyzed. The saved medications alone can still be checked.</p>
            )}
            {result.skipped.length > 0 && (
              <>
                <p>Skipped:</p>
                <ul className="plain-list">
                  {result.skipped.map((s) => (
                    <li key={s.file_id} className="wrap">{s.filename} – {s.reason}</li>
                  ))}
                </ul>
              </>
            )}
            <WarningList warnings={result.warnings} />
            {result.blocking.length > 0 && (
              <div className="state-box state-warning" role="alert">
                <AlertTriangle size={16} />
                <div>
                  <strong>Analysis cannot start yet</strong>
                  <ul className="plain-list">
                    {result.blocking.map((b) => (
                      <li key={b.file_id} className="wrap"><strong>{b.filename}:</strong> {b.message}</li>
                    ))}
                  </ul>
                  <button type="button" className="btn btn-small btn-ghost" onClick={onGoToFiles}>
                    Review in Files
                  </button>
                </div>
              </div>
            )}
            <div className="inline-actions">
              <button type="button" className="btn btn-primary" onClick={start}
                disabled={result.blocking.length > 0 || starting}>
                {starting ? <LoaderCircle className="spin" size={16} /> : <Play size={16} />}
                Start analysis
              </button>
              <button type="button" className="btn btn-ghost" onClick={() => setReview(null)}>Cancel</button>
            </div>
          </div>
        )}
      </Card>

      {failure && (
        <Card title="Analysis failed" icon={<XCircle size={18} />}
          actions={<button type="button" className="btn btn-small btn-ghost" onClick={() => setFailure(null)}>Dismiss</button>}>
          <div className="state-box state-error" role="alert">{failure.error || "The analysis failed."}</div>
          <AgentSteps agents={failure.agents} label="Failed run agents" />
        </Card>
      )}

      {activeRun && <RunProgress runId={activeRun} onFinished={finished} />}

      <Card title={`Analysis history${sorted.length ? ` (${sorted.length})` : ""}`} icon={<History size={18} />}>
        {runs.loading && !runs.data && <Loading text="Loading analyses…" />}
        <ErrorBox error={runs.error} onRetry={runs.reload} />
        {runs.data && sorted.length === 0 && (
          <Empty art="documents" title="No analyses yet">Upload files, then click “Run analysis” to see results here.</Empty>
        )}
        {sorted.length > 0 && (
          <ul className="run-list scroll-region scroll-short" aria-label="Analysis history">
            {sorted.map((r) => (
              <li key={r.run_id}>
                <button type="button"
                  className={`run-row ${r.run_id === selectedRunId ? "selected" : ""}`}
                  disabled={r.status !== "completed"}
                  onClick={() => setSelectedRunId(r.run_id)}>
                  <span className="wrap"><strong>{formatDate(r.created_at)}</strong> <small>{r.run_id}</small></span>
                  <span className="run-files">{r.input_files?.length || 0} file(s)</span>
                  <Badge tone={STATUS_TONE[r.status] || "muted"}>{r.status}</Badge>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {selectedRunId && (
        <>
          {detail.loading && <Loading text="Loading analysis…" />}
          <ErrorBox error={detail.error} onRetry={detail.reload} />
          {detail.data && (
            <>
              <Card title="Agent execution" icon={<CheckCircle2 size={18} />}>
                <AgentSteps agents={detail.data.agents} />
              </Card>
              {detail.data.report ? (
                <ReportDisplay report={detail.data.report} changes={detail.data.changes} />
              ) : (
                <Empty title="No report">This run did not produce a report{detail.data.error ? `: ${detail.data.error}` : "."}</Empty>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
