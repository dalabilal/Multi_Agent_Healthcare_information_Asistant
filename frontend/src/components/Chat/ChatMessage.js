import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { BookOpen, ClipboardList, CloudOff, ExternalLink, Eye, MessageCircleHeart, ShieldAlert, Sparkles } from "lucide-react";
import { VerificationBadge } from "../common/Common";

const Link = ({ href, children }) => (
  <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>
);

export function Markdown({ children }) {
  return (
    <div className="md">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ a: Link }}>{children || ""}</ReactMarkdown>
    </div>
  );
}

export function answerKind(r) {
  if (r.status === "llm_unavailable") return { key: "llm-down", label: "AI assistant not connected", icon: CloudOff };
  if (r.status === "out_of_scope") return { key: "scope", label: "Medical topics only", icon: MessageCircleHeart };
  if (r.status === "declined") return { key: "declined", label: "Can’t help with that", icon: ShieldAlert };
  if (r.status === "insufficient_evidence") return { key: "insufficient", label: "Not enough evidence", icon: ShieldAlert };
  if (r.intent === "medical_knowledge") return { key: "knowledge", label: "Medical knowledge", icon: BookOpen };
  return { key: "records", label: "From patient records", icon: ClipboardList };
}

const PATIENT_SOURCE_NAME = {
  model_output: "Model output", dataset: "Drug dataset", analysis: "Analysis", profile: "Saved profile",
};

function Source({ c, onViewSource }) {
  if (c.type === "medical_source") {
    return (
      <li className="src src-web">
        <span className="src-n">{c.id}</span>
        <div className="src-main">
          <a href={c.url} target="_blank" rel="noreferrer noopener" className="src-title wrap">
            {c.title || c.source_name} <ExternalLink size={12} aria-hidden="true" />
          </a>
          <small className="muted wrap">{c.source_name}{c.kind === "interaction_dataset" ? " · reference dataset" : ""}</small>
          {c.excerpt && <blockquote className="wrap">{c.excerpt}</blockquote>}
        </div>
      </li>
    );
  }
  return (
    <li className="src">
      <span className="src-n">{c.id}</span>
      <div className="src-main">
        <strong className="wrap">{c.filename || PATIENT_SOURCE_NAME[c.type] || "Patient record"}</strong>
        <small className="muted">{c.page ? `page ${c.page}` : ""}{c.run_id ? ` · run ${c.run_id}` : ""}</small>
        {c.excerpt && <blockquote className="wrap">“{c.excerpt}”</blockquote>}
        <div className="src-actions">
          <VerificationBadge status={c.verification_status} />
          {c.file_id && c.page && c.type === "document" && (
            <button type="button" className="btn btn-small btn-ghost"
              onClick={() => onViewSource({ fileId: c.file_id, page: c.page, excerpt: c.excerpt, filename: c.filename })}>
              <Eye size={13} /> View source
            </button>
          )}
        </div>
      </div>
    </li>
  );
}

export function AssistantMessage({ response: r, onViewSource }) {
  const kind = answerKind(r);
  const Icon = kind.icon;
  const isError = r.status === "llm_unavailable";
  return (
    <div className={`msg msg-assistant kind-${kind.key}`} role={isError ? "alert" : undefined}>
      <span className="msg-avatar" aria-hidden="true"><Sparkles size={14} /></span>
      <div className="msg-bubble">
        <span className="answer-tags">
          <span className={`answer-badge badge-${kind.key}`}><Icon size={12} /> {kind.label}</span>
          {r.generated_by === "llm" && <span className="answer-tag">AI</span>}
          {r.rephrased && <span className="answer-tag">new wording</span>}
        </span>
        <Markdown>{r.answer}</Markdown>
        {r.citations?.length > 0 && (
          <details className="sources" open>
            <summary>Sources ({r.citations.length})</summary>
            <ol className="src-list" aria-label="Sources">
              {r.citations.map((c) => <Source key={`${c.type}-${c.id}`} c={c} onViewSource={onViewSource} />)}
            </ol>
          </details>
        )}
        {r.limitations?.length > 0 && (
          <ul className="chat-limits">{r.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
        )}
        {r.generated_by === "llm" && <small className="muted">Written by an AI assistant using only the sources above.</small>}
        {r.disclaimer && <small className="disclaimer">{r.disclaimer}</small>}
      </div>
    </div>
  );
}
