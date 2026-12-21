import { AlertCircle, Inbox, Info, LoaderCircle } from "lucide-react";
import { IDENTITY, VERIFICATION } from "../../utils/format";
import { ILLUSTRATIONS } from "./Illustrations";

export function Loading({ text = "Loading…" }) {
  return (
    <div className="state-box state-loading" role="status">
      <LoaderCircle className="spin" size={20} />
      {text}
    </div>
  );
}

export function ErrorBox({ error, onRetry }) {
  if (!error) return null;
  return (
    <div className="state-box state-error" role="alert">
      <AlertCircle size={18} />
      <span>{error.message || String(error)}</span>
      {onRetry && (
        <button type="button" className="btn btn-small btn-ghost" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}

export function Empty({ title, children, art }) {
  return (
    <div className="state-box state-empty">
      {art && ILLUSTRATIONS[art] ? <span className="empty-art">{ILLUSTRATIONS[art]}</span> : <Inbox size={22} />}
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  );
}

export function Hint({ children }) {
  return (
    <span className="hint" tabIndex={0} role="note" aria-label={String(children)}>
      <Info size={13} />
      <span className="hint-bubble">{children}</span>
    </span>
  );
}

export function Badge({ tone = "muted", children, title }) {
  return (
    <span className={`badge badge-${tone}`} title={title}>
      {children}
    </span>
  );
}

export function VerificationBadge({ status }) {
  const meta = VERIFICATION[status] || { label: status || "Unknown", tone: "muted" };
  return <Badge tone={meta.tone}>{meta.label}</Badge>;
}

export function IdentityBadge({ status }) {
  const meta = IDENTITY[status] || { label: status || "Unknown", tone: "muted" };
  return <Badge tone={meta.tone}>{meta.label}</Badge>;
}

export function Card({ title, icon, actions, children, className = "" }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="card-head">
          <h3>
            {icon}
            {title}
          </h3>
          {actions}
        </header>
      )}
      {children}
    </section>
  );
}
