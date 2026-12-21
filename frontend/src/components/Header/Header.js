import { useEffect, useState } from "react";
import { HeartPulse } from "lucide-react";
import { api } from "../../services/api";
import "./Header.css";

// The indicator reflects a real /health call, not a hard-coded label.
export default function Header() {
  const [state, setState] = useState("checking");

  useEffect(() => {
    let alive = true;
    api
      .health()
      .then(() => alive && setState("online"))
      .catch(() => alive && setState("offline"));
    return () => {
      alive = false;
    };
  }, []);

  const text = { checking: "Checking backend…", online: "Backend online", offline: "Backend unreachable" }[state];

  return (
    <header className="dashboard-header">
      <div className="brand">
        <div className="brand-icon"><HeartPulse size={25} /></div>
        <div>
          <h1>Health<span>Sync</span></h1>
          <p>Your friendly medical-records assistant</p>
        </div>
      </div>
      <div className={`status status-${state}`} role="status">
        <span className="status-dot" />
        {text}
      </div>
    </header>
  );
}
