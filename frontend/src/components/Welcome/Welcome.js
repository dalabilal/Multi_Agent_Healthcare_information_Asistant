import { Activity, ShieldCheck } from "lucide-react";
import "./Welcome.css";

export default function Welcome() {
  return (
    <section className="welcome-section">
      <div className="welcome-tag"><Activity size={14} />SMART MEDICAL ASSISTANCE</div>
      <h2>Better insights.<br /><span>Better healthcare.</span></h2>
      <p>Bring patient information and medical documents together. Our multi-agent system helps organize medical data into a structured report.</p>
      <div className="welcome-note"><ShieldCheck size={17} />Secure medical information processing</div>
    </section>
  );
}
