import { useState } from "react";
import { CheckCircle2, CircleDashed, Microscope, XCircle } from "lucide-react";
import { urls } from "../../services/api";
import { formatLabel, formatScore } from "../../utils/format";
import { Badge, Empty } from "../common/Common";

export function PipelineStages({ stages }) {
  if (!stages?.length) {
    return <p className="muted">No pipeline record was stored for this X-ray.</p>;
  }
  return (
    <ol className="pipeline" aria-label="X-ray pipeline">
      {stages.map((s, i) => (
        <li key={s.key} className={`pipeline-stage stage-${s.status}`} data-testid={`stage-${s.key}`}>
          <span className="stage-index">
            {s.status === "completed" ? <CheckCircle2 size={18} /> :
              s.status === "failed" ? <XCircle size={18} /> : <CircleDashed size={18} />}
          </span>
          <div className="stage-body">
            <div className="stage-title">
              <strong>{i + 1}. {s.title}</strong>
              <Badge tone={s.status === "completed" ? "ok" : s.status === "failed" ? "danger" : "muted"}>
                {s.status}
              </Badge>
              {s.duration_seconds != null && <small>{Number(s.duration_seconds).toFixed(2)} s</small>}
            </div>
            {s.message && <p className="wrap">{s.message}</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}

function GradcamCompare({ runId, artifacts, label }) {
  const by = Object.fromEntries(artifacts.map((a) => [a.kind, a]));
  const [mix, setMix] = useState(50);
  const src = (kind) => by[kind] && urls.artifact(runId, by[kind].name);

  return (
    <div className="gradcam">
      <div className="gradcam-triple">
        {["original", "heatmap", "overlay"].map((kind) =>
          by[kind] ? (
            <figure key={kind}>
              <img src={src(kind)} alt={`${formatLabel(kind)} (${label})`} loading="lazy" />
              <figcaption>{formatLabel(kind)}</figcaption>
            </figure>
          ) : null,
        )}
      </div>

      {by.original && by.overlay && (
        <div className="compare">
          <h5>Compare original ↔ Grad-CAM overlay</h5>
          <div className="compare-stage" data-testid="compare-stage">
            <img src={src("original")} alt="Compare: original" />
            <img
              className="compare-top"
              src={src("overlay")}
              alt="Compare: overlay"
              style={{ clipPath: `inset(0 ${100 - mix}% 0 0)` }}
            />
            <span className="compare-line" style={{ left: `${mix}%` }} />
          </div>
          <label className="compare-slider">
            <span>Overlay {mix}% · Original {100 - mix}%</span>
            <input type="range" min="0" max="100" value={mix}
              aria-label="Compare original and overlay"
              onChange={(e) => setMix(Number(e.target.value))} />
          </label>
        </div>
      )}
    </div>
  );
}

export default function XrayPanel({ xrayResults, runId }) {
  if (!xrayResults?.length) {
    return <Empty title="No X-ray in this analysis">Upload a chest X-ray and run a new analysis.</Empty>;
  }
  return (
    <div className="stack">
      {xrayResults.map((x, idx) => {
        const exp = x.explainability;
        const labels = [...(x.labels || [])].sort((a, b) => b.score - a.score).slice(0, 10);
        return (
          <article className="xray-result" key={`${x.image_id}-${idx}`}>
            <header className="xray-head">
              <h4><Microscope size={17} /> <span className="wrap">{x.filename || x.image_id}</span></h4>
              <Badge tone={x.status === "completed" ? "ok" : "danger"}>{x.status}</Badge>
            </header>
            <p className="muted">Model: {x.model_name}{x.model_version ? ` · ${x.model_version}` : ""}</p>

            <h5>Pipeline</h5>
            <PipelineStages stages={x.pipeline} />

            <h5>Model scores</h5>
            {labels.length > 0 ? (
              <div className="score-list" aria-label="Model scores">
                {labels.map((item) => (
                  <div className="score-row" key={item.label}>
                    <div className="score-label">
                      <span>{formatLabel(item.label)}</span>
                      <strong>{formatScore(item.score)}</strong>
                    </div>
                    <div className="score-track">
                      <div className="score-fill" style={{ width: `${Math.max(0, Math.min(item.score * 100, 100))}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="muted">No scores were produced.</p>
            )}
            <p className="score-note">
              Model scores are not diagnoses and are not calibrated clinical probabilities. Showing the top 10.
            </p>

            <h5>Grad-CAM explainability</h5>
            {exp?.artifacts?.length && runId ? (
              <>
                <p className="muted">
                  {exp.method}
                  {exp.target_label ? ` for “${formatLabel(exp.target_label)}”` : ""}
                  {exp.target_layer ? ` · layer ${exp.target_layer}` : ""}
                </p>
                <GradcamCompare runId={runId} artifacts={exp.artifacts} label={exp.target_label || "target"} />
                <p className="score-note">{exp.note}</p>
              </>
            ) : (
              <p className="muted">{exp?.message || "No Grad-CAM images were produced for this X-ray."}</p>
            )}

            {x.limitations?.length > 0 && (
              <ul className="plain-list muted">
                {x.limitations.map((l, i) => <li key={i}>{l}</li>)}
              </ul>
            )}
          </article>
        );
      })}
    </div>
  );
}
