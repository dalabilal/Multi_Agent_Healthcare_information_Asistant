
import {
  ClipboardList,
  HeartPulse,
  Pill,
  ShieldAlert,
  UserRound,
} from "lucide-react";

import "../PatientForm/PatientForm.css";

export default function PatientInformationStep({
  patient,
  onPatientChange,
}) {
  return (
    <section className="form-section wizard-form-section">
      <div className="section-heading">
        <div className="section-icon patient-icon">
          <UserRound size={20} />
        </div>

        <div>
          <span className="section-number">02 / PATIENT DETAILS</span>
          <h3>Patient Information</h3>
          <p>Review or complete the patient's medical information.</p>
        </div>
      </div>

      <div className="form-grid">
        <div className="form-group full-width">
          <label htmlFor="fullName">Full Name</label>
          <input
            id="fullName"
            type="text"
            name="fullName"
            placeholder="Enter patient's full name"
            value={patient.fullName || ""}
            onChange={onPatientChange}
            maxLength="150"
          />
        </div>

        <div className="form-group full-width">
          <label htmlFor="patientId">Patient ID</label>
          <input
            id="patientId"
            type="text"
            name="patientId"
            placeholder="Enter existing Patient ID"
            value={patient.patientId}
            onChange={onPatientChange}
            disabled={Boolean(patient.patientId && patient.patientId.startsWith("pat_"))}
          />
          <small className="field-hint">
            Existing patient IDs are kept unchanged.
          </small>
        </div>

        <div className="form-group">
          <label htmlFor="age">Age</label>
          <input
            id="age"
            type="number"
            name="age"
            placeholder="Enter age"
            min="0"
            max="130"
            value={patient.age}
            onChange={onPatientChange}
          />
        </div>

        <div className="form-group">
          <label htmlFor="sex">Sex</label>
          <select
            id="sex"
            name="sex"
            value={patient.sex}
            onChange={onPatientChange}
          >
            <option value="">Select sex</option>
            <option value="Male">Male</option>
            <option value="Female">Female</option>
            <option value="Other">Other</option>
          </select>
        </div>

        <div className="form-group">
          <label htmlFor="medications">
            <Pill size={14} />
            Current Medications
          </label>
          <textarea
            id="medications"
            name="medications"
            placeholder="e.g. Aspirin, Metformin"
            value={patient.medications}
            onChange={onPatientChange}
            rows="2"
          />
          <small className="field-hint">
            Separate multiple medications with commas.
          </small>
        </div>

        <div className="form-group">
          <label htmlFor="medicalConditions">
            <HeartPulse size={14} />
            Medical Conditions
          </label>
          <textarea
            id="medicalConditions"
            name="medicalConditions"
            placeholder="e.g. Type 2 Diabetes, Hypertension"
            value={patient.medicalConditions}
            onChange={onPatientChange}
            rows="2"
          />
          <small className="field-hint">
            Enter known medical conditions, separated by commas.
          </small>
        </div>

        <div className="form-group">
          <label htmlFor="allergies">
            <ShieldAlert size={14} />
            Allergies
          </label>
          <textarea
            id="allergies"
            name="allergies"
            placeholder="e.g. Penicillin, Peanuts"
            value={patient.allergies}
            onChange={onPatientChange}
            rows="2"
          />
          <small className="field-hint">
            Leave empty if there are no known allergies.
          </small>
        </div>

        <div className="form-group full-width">
          <label htmlFor="medicalHistory">
            <ClipboardList size={14} />
            Medical History
          </label>
          <textarea
            id="medicalHistory"
            name="medicalHistory"
            placeholder="e.g. Previous surgery, History of hypertension"
            value={patient.medicalHistory}
            onChange={onPatientChange}
            rows="3"
          />
          <small className="field-hint">
            Add relevant previous medical information, separated by commas.
          </small>
        </div>
      </div>
    </section>
  );
}
