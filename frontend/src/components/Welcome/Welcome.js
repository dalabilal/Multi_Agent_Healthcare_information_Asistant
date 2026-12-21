import { Activity, FileUp, Sparkles, UserPlus } from "lucide-react";
import "./Welcome.css";

const STEPS = [
  { icon: UserPlus, title: "Add a patient", text: "Create a profile with the basic details. We give every patient a permanent ID." },
  { icon: FileUp, title: "Upload reports & X-ray", text: "Drop in PDF reports and a chest X-ray. We read them and check they belong to the right person." },
  { icon: Sparkles, title: "Get insights", text: "See what changed over time, medicine safety checks, an explained X-ray and a ready-to-share PDF." },
];

export default function Welcome() {
  return (
    <section className="welcome-section hero">
      <div className="hero-text">
        <div className="welcome-tag"><Activity size={14} />SMART MEDICAL ASSISTANCE</div>
        <h2>Better insights.<br /><span>Better healthcare.</span></h2>
        <p>Bring a patient’s reports, medicines and X-rays together in one calm place. Ask questions in plain language and always see where each answer comes from.</p>
      </div>
      <ol className="how-it-works" aria-label="How it works">
        {STEPS.map(({ icon: Icon, title, text }, i) => (
          <li key={title} className="how-step" style={{ "--i": i }}>
            <span className="how-num">{i + 1}</span>
            <span className="how-icon"><Icon size={20} /></span>
            <div><strong>{title}</strong><p>{text}</p></div>
          </li>
        ))}
      </ol>
    </section>
  );
}
