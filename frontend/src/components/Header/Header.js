import { HeartPulse } from "lucide-react";
import "./Header.css";

export default function Header() {
  return (
    <header className="dashboard-header">
      <div className="brand">
        <div className="brand-icon"><HeartPulse size={25} /></div>
        <div>
          <h1>Health<span>Sync</span></h1>
          <p>Multi-Agent Healthcare Assistant</p>
        </div>
      </div>
      <div className="status"><span className="status-dot" />System Ready</div>
    </header>
  );
}
