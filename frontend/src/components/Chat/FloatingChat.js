import { useEffect, useRef, useState } from "react";
import { AlertTriangle, MessageCircle, Send, Sparkles, WifiOff, X } from "lucide-react";
import { api } from "../../services/api";
import { Empty } from "../common/Common";
import { AssistantMessage } from "./ChatMessage";

const ABOUT_PATIENT = [
  "What medications is the patient taking?",
  "Compare the latest lab results",
  "What changed since the previous report?",
  "Where does it say the patient takes their medicine?",
];
const GENERAL = [
  "What is hypertension?",
  "What are the side effects of warfarin?",
];

const THINKING = [
  "Thinking…",
  "Looking through the records…",
  "Checking trusted medical sources…",
  "Putting the answer together…",
];

function Thinking() {
  const [i, setI] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setI((n) => (n + 1) % THINKING.length), 2000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="msg msg-assistant" role="status" aria-label="The assistant is thinking">
      <span className="msg-avatar"><Sparkles size={14} /></span>
      <div className="msg-bubble typing" data-testid="thinking">
        <span className="think-dots" aria-hidden="true"><i /><i /><i /></span>
        <span className="think-caption">{THINKING[i]}</span>
      </div>
    </div>
  );
}

export default function FloatingChat({ patientId, patientName, onViewSource }) {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [aiStatus, setAiStatus] = useState(null); // null = unknown
  const endRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages, busy, open]);

  useEffect(() => {
    if (!open) return undefined;
    let alive = true;
    setAiStatus(null);
    api.chatStatus().then((s) => alive && setAiStatus(s)).catch(() => alive && setAiStatus(null));
    return () => { alive = false; };
  }, [open]);

  useEffect(() => {
    if (open) inputRef.current?.focus();
    const onKey = (e) => e.key === "Escape" && setOpen(false);
    if (!open) return undefined;
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const send = async (question) => {
    const q = question.trim();
    if (!q || busy) return;
    const history = messages
      .filter((m) => m.role === "user" || m.role === "assistant")
      .slice(-6)
      .map((m) => ({ role: m.role, content: m.role === "user" ? m.text : m.response.answer || "" }));
    setText("");
    setMessages((m) => [...m, { role: "user", text: q }]);
    setBusy(true);
    try {
      const response = await api.chat(patientId, q, history);
      setMessages((m) => [...m, { role: "assistant", response }]);
    } catch (e) {
      setMessages((m) => [...m, { role: "error", text: e.message }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fchat-root">
      {open && (
        <section className="fchat-panel" role="dialog" aria-label="Smart Medical Chat">
          <header className="fchat-head">
            <span className="fchat-head-icon"><Sparkles size={18} /></span>
            <div>
              <strong>Smart Medical Chat</strong>
              <small>Ask about {patientName || "this patient"} or any medical topic</small>
            </div>
            {aiStatus?.llm_connected && <span className="ai-dot" title="AI assistant connected"><i /> AI connected</span>}
            <button type="button" className="fchat-close" onClick={() => setOpen(false)} aria-label="Close chat window">
              <X size={18} />
            </button>
          </header>

          {aiStatus && !aiStatus.llm_connected && (
            <div className="fchat-offline" role="status"><WifiOff size={14} /> <span>{aiStatus.message}</span></div>
          )}

          <div className="fchat-scroll scroll-region" aria-label="Conversation" aria-live="polite">
            {messages.length === 0 && (
              <div className="fchat-welcome">
                <Empty art="chat" title="Hi! How can I help?">
                  Ask about this patient’s records, or a general medical question. I always show where an answer comes from.
                </Empty>
                <p className="fchat-group-title">About this patient</p>
                <div className="chips">
                  {ABOUT_PATIENT.map((s) => <button key={s} type="button" className="chip chip-button" onClick={() => send(s)}>{s}</button>)}
                </div>
                <p className="fchat-group-title">General medical knowledge</p>
                <div className="chips">
                  {GENERAL.map((s) => <button key={s} type="button" className="chip chip-button" onClick={() => send(s)}>{s}</button>)}
                </div>
              </div>
            )}
            {messages.map((m, i) =>
              m.role === "user" ? (
                <div key={i} className="msg msg-user"><div className="msg-bubble wrap">{m.text}</div></div>
              ) : m.role === "error" ? (
                <div key={i} className="msg msg-error" role="alert"><AlertTriangle size={14} /> {m.text}</div>
              ) : (
                <AssistantMessage key={i} response={m.response} onViewSource={onViewSource} />
              ),
            )}
            {busy && <Thinking />}
            <div ref={endRef} />
          </div>

          <form className="fchat-form" onSubmit={(e) => { e.preventDefault(); send(text); }}>
            <input ref={inputRef} value={text} onChange={(e) => setText(e.target.value)} maxLength={2000}
              aria-label="Ask a question" placeholder="Type your question…" />
            <button type="submit" className="fchat-send" disabled={busy || !text.trim()} aria-label="Send">
              <Send size={16} />
            </button>
          </form>
          <p className="fchat-note">Information only — not a diagnosis or treatment advice.</p>
        </section>
      )}

      <button type="button" className={`fchat-fab ${open ? "is-open" : ""}`} onClick={() => setOpen((o) => !o)}
        aria-label={open ? "Close chat" : "Open chat assistant"} aria-expanded={open}>
        {open ? <X size={24} /> : <MessageCircle size={26} />}
        {!open && <span className="fchat-pulse" aria-hidden="true" />}
      </button>
    </div>
  );
}
