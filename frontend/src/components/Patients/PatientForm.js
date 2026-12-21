import { useState } from "react";
import { LoaderCircle, Save } from "lucide-react";
import { parseList } from "../../utils/format";

const SEXES = ["", "Female", "Male", "Other"];

export function toFormState(patient) {
  return {
    fullName: patient?.full_name || "",
    age: patient?.age ?? "",
    sex: patient?.sex || "",
    conditions: (patient?.medical_conditions || []).join(", "),
    medications: (patient?.medications || []).join(", "),
    allergies: (patient?.allergies || []).join(", "),
    history: (patient?.medical_history || []).join("\n"),
  };
}

export function toPayload(form) {
  return {
    full_name: form.fullName.trim() || null,
    age: form.age === "" ? null : Number(form.age),
    sex: form.sex || null,
    medical_conditions: parseList(form.conditions),
    medications: parseList(form.medications),
    allergies: parseList(form.allergies),
    medical_history: form.history.split("\n").map((s) => s.trim()).filter(Boolean),
  };
}

// Used both for registering and for editing a patient. The patient ID is never
// editable: the backend generates it once.
export default function PatientForm({ initial, submitLabel, onSubmit, onCancel, busy }) {
  const [form, setForm] = useState(() => toFormState(initial));
  const [localError, setLocalError] = useState("");
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = (event) => {
    event.preventDefault();
    if (!form.fullName.trim()) {
      setLocalError("Full name is required.");
      return;
    }
    if (form.age !== "" && (Number(form.age) < 0 || Number(form.age) > 130)) {
      setLocalError("Age must be between 0 and 130.");
      return;
    }
    setLocalError("");
    onSubmit(toPayload(form));
  };

  return (
    <form className="patient-form" onSubmit={submit} noValidate>
      <div className="form-grid">
        <label className="field">
          <span>Full name *</span>
          <input value={form.fullName} onChange={set("fullName")} maxLength={150} autoComplete="off" />
        </label>
        <label className="field">
          <span>Age</span>
          <input type="number" min="0" max="130" value={form.age} onChange={set("age")} />
        </label>
        <label className="field">
          <span>Sex</span>
          <select value={form.sex} onChange={set("sex")}>
            {SEXES.map((s) => (
              <option key={s} value={s}>{s || "Not specified"}</option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Known conditions</span>
          <input value={form.conditions} onChange={set("conditions")} placeholder="Comma separated" />
        </label>
        <label className="field">
          <span>Current medications</span>
          <input value={form.medications} onChange={set("medications")} placeholder="Comma separated" />
        </label>
        <label className="field">
          <span>Allergies</span>
          <input value={form.allergies} onChange={set("allergies")} placeholder="Comma separated" />
        </label>
        <label className="field field-wide">
          <span>Medical history</span>
          <textarea rows={3} value={form.history} onChange={set("history")} placeholder="One entry per line" />
        </label>
      </div>
      {localError && <p className="form-error" role="alert">{localError}</p>}
      <div className="form-actions">
        {onCancel && (
          <button type="button" className="btn btn-ghost" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
        )}
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? <LoaderCircle className="spin" size={16} /> : <Save size={16} />}
          {submitLabel}
        </button>
      </div>
    </form>
  );
}
