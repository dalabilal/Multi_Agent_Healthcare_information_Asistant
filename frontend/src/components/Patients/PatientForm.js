import { useState } from "react";
import { LoaderCircle, Save } from "lucide-react";
import { parseList } from "../../utils/format";

const SEXES = ["", "Female", "Male", "Other"];
const ID_TYPES = [
  ["national_id", "National ID"],
  ["passport", "Passport"],
];
const cleanId = (value) => value.replace(/[\s\-./]/g, "");

export function toFormState(patient) {
  return {
    fullName: patient?.full_name || "",
    age: patient?.age ?? "",
    sex: patient?.sex || "",
    // The stored number is never sent to the browser; only a masked copy.
    idType: patient?.id_type || "national_id",
    nationalId: "",
    currentIdMasked: patient?.national_id_masked || "",
    removeId: false,
    conditions: (patient?.medical_conditions || []).join(", "),
    medications: (patient?.medications || []).join(", "),
    allergies: (patient?.allergies || []).join(", "),
    history: (patient?.medical_history || []).join("\n"),
  };
}

export function toPayload(form) {
  const identity = {};
  if (form.nationalId.trim()) {
    identity.id_type = form.idType;
    identity.national_id = cleanId(form.nationalId);
  } else if (form.removeId) {
    identity.national_id = ""; // remove the saved number
  } // left empty: keep whatever is saved
  return {
    full_name: form.fullName.trim() || null,
    age: form.age === "" ? null : Number(form.age),
    sex: form.sex || null,
    ...identity,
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
    const id = cleanId(form.nationalId);
    if (id && form.idType === "national_id" && !/^\d{5,12}$/.test(id)) {
      setLocalError("A national ID must contain 5 to 12 digits.");
      return;
    }
    if (id && form.idType === "passport" && !/^[A-Za-z0-9]{5,20}$/.test(id)) {
      setLocalError("A passport number must contain 5 to 20 letters or digits.");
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
          <span>ID type</span>
          <select value={form.idType} onChange={set("idType")}>
            {ID_TYPES.map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>ID number (optional)</span>
          <input
            value={form.nationalId}
            onChange={set("nationalId")}
            maxLength={40}
            autoComplete="off"
            inputMode={form.idType === "national_id" ? "numeric" : "text"}
            placeholder={form.currentIdMasked ? `Saved: ${form.currentIdMasked} (leave empty to keep)` : "Prevents duplicate patients"}
            disabled={form.removeId}
          />
          {form.currentIdMasked && (
            <span className="checkbox-row">
              <input
                type="checkbox"
                checked={form.removeId}
                onChange={(e) => setForm((f) => ({ ...f, removeId: e.target.checked, nationalId: "" }))}
              />{" "}
              Remove the saved ID number
            </span>
          )}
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
