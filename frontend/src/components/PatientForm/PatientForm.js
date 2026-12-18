
import {
  ArrowRight,
  ClipboardList,
  FileImage,
  FileText,
  HeartPulse,
  LoaderCircle,
  Pill,
  ShieldAlert,
  ShieldCheck,
  UploadCloud,
  UserRound,
  X,
} from "lucide-react";
import "./PatientForm.css";

export default function PatientForm({
  patient,
  onPatientChange,
  xrayFile,
  pdfFile,
  onFileChange,
  onRemoveFile,
  formatFileSize,
  isSubmitting,
  message,
  messageType,
  onSubmit,
}) {
  return (
    <form onSubmit={onSubmit}>
      <section className="form-section">
        <div className="section-heading">
          <div className="section-icon patient-icon">
            <UserRound size={20} />
          </div>

          <div>
            <span className="section-number">01 / PATIENT DETAILS</span>
            <h3>Patient Information</h3>
            <p>
              Enter patient details or use an existing Patient ID.
            </p>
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
            <label htmlFor="patientId">Existing Patient ID</label>
            <input
              id="patientId"
              type="text"
              name="patientId"
              placeholder="Leave empty to create a new patient"
              value={patient.patientId}
              onChange={onPatientChange}
            />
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

      <section className="form-section">
        <div className="section-heading">
          <div className="section-icon documents-icon">
            <FileText size={20} />
          </div>

          <div>
            <span className="section-number">02 / MEDICAL FILES</span>
            <h3>Upload Medical Documents</h3>
            <p>
              Add an X-ray image or an existing medical report.
            </p>
          </div>
        </div>

        <div className="upload-grid">
          <div className="upload-card">
            <div className="upload-card-top">
              <div className="upload-icon xray-upload-icon">
                <FileImage size={23} />
              </div>
              <span className="file-type">IMAGE</span>
            </div>

            <h4>Chest X-ray</h4>
            <p>Upload a chest X-ray image for analysis.</p>

            <label htmlFor="xray-upload" className="upload-action">
              <UploadCloud size={17} />
              Choose image
            </label>

            <input
              id="xray-upload"
              className="hidden-file-input"
              type="file"
              accept=".png,.jpg,.jpeg,image/png,image/jpeg"
              onChange={(event) => onFileChange(event, "xray")}
            />

            {xrayFile && (
              <div className="selected-file">
                <FileImage size={17} />
                <div>
                  <strong>{xrayFile.name}</strong>
                  <small>{formatFileSize(xrayFile.size)}</small>
                </div>
                <button
                  type="button"
                  className="remove-file"
                  onClick={() => onRemoveFile("xray")}
                  aria-label="Remove X-ray file"
                >
                  <X size={16} />
                </button>
              </div>
            )}

            <span className="file-hint">PNG or JPG · Max 10 MB</span>
          </div>

          <div className="upload-card">
            <div className="upload-card-top">
              <div className="upload-icon pdf-upload-icon">
                <FileText size={23} />
              </div>
              <span className="file-type">DOCUMENT</span>
            </div>

            <h4>Medical PDF Report</h4>
            <p>Upload an existing medical report.</p>

            <label htmlFor="pdf-upload" className="upload-action">
              <UploadCloud size={17} />
              Choose PDF
            </label>

            <input
              id="pdf-upload"
              className="hidden-file-input"
              type="file"
              accept=".pdf,application/pdf"
              onChange={(event) => onFileChange(event, "pdf")}
            />

            {pdfFile && (
              <div className="selected-file">
                <FileText size={17} />
                <div>
                  <strong>{pdfFile.name}</strong>
                  <small>{formatFileSize(pdfFile.size)}</small>
                </div>
                <button
                  type="button"
                  className="remove-file"
                  onClick={() => onRemoveFile("pdf")}
                  aria-label="Remove PDF file"
                >
                  <X size={16} />
                </button>
              </div>
            )}

            <span className="file-hint">PDF only · Max 10 MB</span>
          </div>
        </div>
      </section>

      <div className="form-footer">
        <div className="privacy-note">
          <ShieldCheck size={17} />
          <span>
            {isSubmitting
              ? "Please wait while your files are uploaded..."
              : "Your files will be uploaded when you start analysis."}
          </span>
        </div>

        <button
          type="submit"
          className="submit-button"
          disabled={isSubmitting}
        >
          {isSubmitting ? (
            <>
              Processing
              <LoaderCircle size={18} className="spin" />
            </>
          ) : (
            <>
              Run Analysis
              <ArrowRight size={18} />
            </>
          )}
        </button>
      </div>

      {message && (
        <div
          className={`form-message ${messageType}`}
          role="status"
        >
          {message}
        </div>
      )}
    </form>
  );
}
