import { useEffect, useState } from "react";
import { ChevronRight, Plus, Search } from "lucide-react";
import { api } from "../../services/api";
import useAsync from "../../utils/useAsync";
import { avatarColor, initials } from "../../utils/format";
import { Empty, ErrorBox, Loading } from "../common/Common";

export default function PatientsPage({ onSelect, onAdd }) {
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");

  useEffect(() => {
    const t = setTimeout(() => setQuery(search.trim()), 250);
    return () => clearTimeout(t);
  }, [search]);

  const { data, error, loading, reload } = useAsync(() => api.listPatients(query), [query]);

  return (
    <section className="patients-page">
      <div className="page-head">
        <div>
          <h2>Patients</h2>
          <p className="muted">Pick a patient to see their story: reports, medicines, timeline and X-ray insights.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={onAdd}>
          <Plus size={16} /> Add patient
        </button>
      </div>

      <label className="search-box">
        <Search size={16} />
        <input
          type="search"
          aria-label="Search patients by name or ID"
          placeholder="Search by name, patient ID or full ID number"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </label>

      {loading && !data && <Loading text="Loading patients…" />}
      <ErrorBox error={error} onRetry={reload} />
      {data && data.length === 0 && (
        <Empty art="people" title={query ? "No patients match your search" : "No patients yet"}>
          {query ? "Try a different name or ID." : "Add your first patient to get started."}
        </Empty>
      )}
      {data && data.length > 0 && (
        <ul className="patient-list scroll-region" aria-label="Patients">
          {data.map((p) => (
            <li key={p.patient_id}>
              <button type="button" className="patient-row" onClick={() => onSelect(p.patient_id)}>
                <span className="avatar" style={{ background: avatarColor(p.patient_id) }} aria-hidden="true">{initials(p.full_name)}</span>
                <span className="patient-row-main">
                  <strong>{p.full_name || "Unnamed patient"}</strong>
                  <small>{p.patient_id}</small>
                </span>
                <span className="patient-row-meta">
                  {[p.age != null ? `${p.age} y` : null, p.sex].filter(Boolean).join(" · ") || "—"}
                </span>
                <ChevronRight size={16} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
