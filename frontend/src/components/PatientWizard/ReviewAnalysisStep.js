
import {
  ClipboardCheck,
  FileImage,
  FileText,
  HeartPulse,
  Pill,
  ShieldAlert,
  UserRound,
  Play,
} from "lucide-react";

import "../PatientForm/PatientForm.css";

function SummaryItem({ label, value }) {
  return (
    <div className="review-summary-item">
      <span>{label}</span>
      <strong>{value || "Not provided"}</strong>
    </div>
  );
}

export default function ReviewAnalysisStep({
  patient,
  xrayFile,
  pdfFile,
  onStartAnalysis,
  isSubmitting,
}) {
  const listValue = (value) =>
    value?.trim()
      ? value.split(",").map((item) => item.trim()).filter(Boolean).join(", ")
      : "None provided";

  return (
    <section className="form-section wizard-form-section">
      <div className="section-heading">
        <div className="section-icon documents-icon">
          <ClipboardCheck size={20} />
        </div>

        <div>
          <span className="section-number">04 / FINAL REVIEW</span>
          <h3>Review Before Analysis</h3>
          <p>Make sure the patient information and uploaded files are correct.</p>
        </div>
      </div>

      <div className="review-section">
        <h4>
          <UserRound size={17} />
          Patient Information
        </h4>

        <div className="review-summary-grid">
          <SummaryItem label="Full Name" value={patient.fullName} />
          <SummaryItem label="Patient ID" value={patient.patientId} />
          <SummaryItem label="Age" value={patient.age} />
          <SummaryItem label="Sex" value={patient.sex} />
        </div>
      </div>

      <div className="review-section">
        <h4>
          <HeartPulse size={17} />
          Medical Information
        </h4>

        <div className="review-medical-list">
          <div>
            <Pill size={16} />
            <span>
              <strong>Medications:</strong> {listValue(patient.medications)}
            </span>
          </div>

          <div>
            <HeartPulse size={16} />
            <span>
              <strong>Conditions:</strong> {listValue(patient.medicalConditions)}
            </span>
          </div>

          <div>
            <ShieldAlert size={16} />
            <span>
              <strong>Allergies:</strong> {listValue(patient.allergies)}
            </span>
          </div>

          <div>
            <ClipboardCheck size={16} />
            <span>
              <strong>Medical History:</strong> {listValue(patient.medicalHistory)}
            </span>
          </div>
        </div>
      </div>

      <div className="review-section">
        <h4>
          <FileText size={17} />
          Uploaded Files
        </h4>

        <div className="review-files">
          <div className="review-file-item">
            <FileImage size={19} />
            <div>
              <strong>Chest X-ray</strong>
              <span>{xrayFile?.name || "No X-ray selected"}</span>
            </div>
          </div>

          <div className="review-file-item">
            <FileText size={19} />
            <div>
              <strong>Medical PDF</strong>
              <span>{pdfFile?.name || "No PDF selected"}</span>
            </div>
          </div>
        </div>
      </div>

      <div className="privacy-note">
        <ShieldAlert size={17} />
        <span>
          This tool provides research and educational decision support.
          It does not replace professional medical judgment.
        </span>
      </div>

      <button
        type="button"
        className="wizard-next-button review-analyze-button"
        onClick={onStartAnalysis}
        disabled={isSubmitting || (!xrayFile && !pdfFile)}
      >
        <Play size={17} />
        {isSubmitting ? "Starting Analysis..." : "Start Analysis"}
      </button>
    </section>
  );
}
