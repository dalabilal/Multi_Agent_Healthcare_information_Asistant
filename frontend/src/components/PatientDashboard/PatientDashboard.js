
import { useMemo, useState } from "react";
import {
  Search,
  Plus,
  Users,
  UserRound,
  ChevronRight,
} from "lucide-react";
import "./PatientDashboard.css";

export default function PatientDashboard({
  patients = [],
  isLoading = false,
  error = "",
  onSelectPatient,
  onAddPatient,
}) {
  const [search, setSearch] = useState("");

  const filteredPatients = useMemo(() => {
    const query = search.trim().toLowerCase();

    if (!query) return patients;

    return patients.filter((patient) => {
      const name = patient.full_name || "";
      const patientId = patient.patient_id || "";
      const age = patient.age?.toString() || "";
      const sex = patient.sex || "";

      return [name, patientId, age, sex].some((value) =>
        value.toLowerCase().includes(query)
      );
    });
  }, [patients, search]);

  const getPatientName = (patient) => {
    if (patient.full_name?.trim()) {
      return patient.full_name;
    }

    return `Patient · ${patient.patient_id.slice(-6)}`;
  };

  return (
    <section className="patient-dashboard">
      <div className="patient-dashboard-heading">
        <div>
          <div className="patient-section-tag">
            <Users size={14} />
            PATIENT MANAGEMENT
          </div>

          <h2>Patient Dashboard</h2>

          <p>
            Manage patient profiles and start a new medical analysis.
          </p>
        </div>

        <button
          type="button"
          className="add-patient-button"
          onClick={onAddPatient}
        >
          <Plus size={18} />
          Add New Patient
        </button>
      </div>

      <div className="patient-dashboard-summary">
        <div className="patient-summary-icon">
          <Users size={21} />
        </div>

        <div>
          <strong>{patients.length}</strong>
          <span>Registered Patients</span>
        </div>
      </div>

      <div className="patient-list-header">
        <h3>All Patients</h3>

        <span>
          {filteredPatients.length}{" "}
          {filteredPatients.length === 1 ? "patient" : "patients"}
        </span>
      </div>

      <div className="patient-search">
        <Search size={18} />

        <input
          type="search"
          placeholder="Search by name, patient ID, age..."
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      </div>

      {error && (
        <div className="patient-dashboard-message error">
          {error}
        </div>
      )}

      {isLoading ? (
        <div className="patient-dashboard-empty">
          Loading patients...
        </div>
      ) : filteredPatients.length === 0 ? (
        <div className="patient-dashboard-empty">
          <div className="patient-empty-icon">
            <UserRound size={28} />
          </div>

          <h3>
            {search ? "No matching patients" : "No patients yet"}
          </h3>

          <p>
            {search
              ? "Try searching with a different name or patient ID."
              : "Add a patient to start organizing medical information."}
          </p>

          {!search && (
            <button
              type="button"
              className="add-patient-button"
              onClick={onAddPatient}
            >
              <Plus size={17} />
              Add First Patient
            </button>
          )}
        </div>
      ) : (
        <div className="patient-list">
          {filteredPatients.map((patient) => (
            <button
              type="button"
              className="patient-card"
              key={patient.patient_id}
              onClick={() => onSelectPatient(patient)}
            >
              <div className="patient-avatar">
                <UserRound size={22} />
              </div>

              <div className="patient-card-info">
                <h4>{getPatientName(patient)}</h4>

                <span className="patient-card-id">
                  {patient.patient_id}
                </span>

                <div className="patient-card-details">
                  <span>
                    {patient.age != null
                      ? `${patient.age} years`
                      : "Age not provided"}
                  </span>

                  <span className="patient-detail-dot">·</span>

                  <span>{patient.sex || "Sex not provided"}</span>
                </div>
              </div>

              <div className="patient-card-action">
                <span>View Profile</span>
                <ChevronRight size={18} />
              </div>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
