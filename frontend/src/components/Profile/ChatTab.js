import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Eye, LoaderCircle, MessageSquare, Send } from "lucide-react";
import { api } from "../../services/api";
import { Badge, VerificationBadge } from "../common/Common";

const SUGGESTIONS = [
  "Summarize this patient",
  "What medications are documented?",
  "Are there drug interactions?",
  "What changed since the previous report?",
  "Which document mentions the latest lab results?",
];

function Assistant({ msg, onViewSource }) {
  const r = msg.response;
  return (
    <div className={`bubble bubble-assistant status-${r.status}`}>
      {r.status === "insufficient_evidence" && <Badge tone="warn">Insufficient evidence</Badge>}
      {r.status === "declined" && <Badge tone="danger">Declined</Badge>}
      <p className="chat-answer wrap">{r.answer}</p>
      {r.citations?.length > 0 && (
        <ol className="citations" aria-label="Citations">
          {r.citations.map((c) => (
            <li key={c.id} className="wrap">
              <span className="cite-id">[{c.id}]</span>{" "}
              <strong>{c.filename || (c.type === "model_output" ? "Model output" : c.type === "dataset" ? "Drug dataset" : c.type === "analysis" ? "Analysis" : "Saved profile")}</strong>
              {c.page ? ` · page ${c.page}` : ""}
              {c.run_id ? ` · run ${c.run_id}` : ""}
              {c.excerpt && <blockquote>“{c.excerpt}”</blockquote>}
              <div className="badge-row">
                <VerificationBadge status={c.verification_status} />
                {c.file_id && c.page && c.type === "document" && (
                  <button type="button" className="btn btn-small btn-ghost"
                    onClick={() => onViewSource({ fileId: c.file_id, page: c.page, excerpt: c.excerpt, filename: c.filename })}>
                    <Eye size={13} /> View source
                  </button>
                )}
              </div>
            </li>
          ))}
        </ol>
      )}
      {r.limitations?.length > 0 && (
        <ul className="chat-limits">{r.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>
      )}
    </div>
  );
}

export default function ChatTab({ patientId, patientName, onViewSource }) {
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages, busy]);

  const send = async (question) => {
    const q = question.trim();
    if (!q || busy) return;
    setText("");
    setMessages((m) => [...m, { role: "user", text: q }]);
    setBusy(true);
    try {
      const response = await api.chat(patientId, q);
      setMessages((m) => [...m, { role: "assistant", response }]);
    } catch (e) {
      setMessages((m) => [...m, { role: "error", text: e.message }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card chat-card">
      <header className="card-head">
        <h3><MessageSquare size={18} />Smart Medical Chat</h3>
        <small className="muted">Answers only from {patientName || "this patient"}’s records</small>
      </header>

      <div className="chat-scroll scroll-region" aria-label="Conversation" aria-live="polite">
        {messages.length === 0 && (
          <div className="chat-empty">
            <p className="muted">
              Ask about this patient’s documents, medications, labs, changes or X-ray. Answers cite their sources and say when the records don’t contain the answer.
            </p>
            <div className="chips">
              {SUGGESTIONS.map((s) => (
                <button key={s} type="button" className="chip chip-button" onClick={() => send(s)}>{s}</button>
              ))}
            </div>
          </div>
        )}
        {messages.map((m, i) =>
          m.role === "user" ? (
            <div key={i} className="bubble bubble-user wrap">{m.text}</div>
          ) : m.role === "error" ? (
            <div key={i} className="bubble bubble-error" role="alert"><AlertTriangle size={14} /> {m.text}</div>
          ) : (
            <Assistant key={i} msg={m} onViewSource={onViewSource} />
          ),
        )}
        {busy && <div className="bubble bubble-assistant" role="status"><LoaderCircle className="spin" size={16} /> Searching the records…</div>}
        <div ref={endRef} />
      </div>

      <form className="chat-form" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <input value={text} onChange={(e) => setText(e.target.value)} maxLength={2000}
          aria-label="Ask a question about this patient" placeholder="Ask about this patient…" />
        <button type="submit" className="btn btn-primary" disabled={busy || !text.trim()}>
          <Send size={16} /> Send
        </button>
      </form>
      <p className="score-note">Not a diagnosis or treatment advice. Verify against the source documents.</p>
    </section>
  );
}
