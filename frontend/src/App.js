import { useState } from "react";
import { ShieldCheck } from "lucide-react";

import Header from "./components/Header/Header";
import Welcome from "./components/Welcome/Welcome";
import PatientsPage from "./components/Patients/PatientsPage";
import NewPatient from "./components/Patients/NewPatient";
import PatientProfile from "./components/Profile/PatientProfile";

import "./App.css";
import "./ui.css";
import "./friendly.css";

export default function App() {
  const [view, setView] = useState({ name: "patients" });
  const toPatients = () => setView({ name: "patients" });

  return (
    <div className="dashboard">
      <Header />
      <main className="dashboard-main">
        {view.name === "patients" && (
          <>
            <Welcome />
            <PatientsPage
              onSelect={(patientId) => setView({ name: "profile", patientId })}
              onAdd={() => setView({ name: "new" })}
            />
          </>
        )}
        {view.name === "new" && (
          <NewPatient
            onBack={toPatients}
            onCreated={(p) => setView({ name: "profile", patientId: p.patient_id })}
          />
        )}
        {view.name === "profile" && (
          <PatientProfile
            key={view.patientId}
            patientId={view.patientId}
            onBack={toPatients}
            onDeleted={toPatients}
          />
        )}

        <div className="medical-disclaimer">
          <ShieldCheck size={18} />
          <p>
            This system is for research and educational decision support only. It is not a medical diagnosis or a
            substitute for professional care. Model outputs are scores, not diagnoses.
          </p>
        </div>
      </main>
      <footer>HealthSync · Multi-Agent Healthcare Assistant</footer>
    </div>
  );
}
