
import { useState } from "react";
import {
  Activity,
  ArrowRight,
  FileImage,
  FileText,
  HeartPulse,
  Pill,
  ShieldCheck,
  Stethoscope,
  UserRound,
  UploadCloud,
  X,
} from "lucide-react";
import "./App.css";

function App() {
  const [patient, setPatient] = useState({
    patientId: "",
    age: "",
    sex: "",
    medications: "",
  });

  const [xrayFile, setXrayFile] = useState(null);
  const [pdfFile, setPdfFile] = useState(null);
  const [message, setMessage] = useState("");
  const [messageType, setMessageType] = useState("");

  const handlePatientChange = (event) => {
    const { name, value } = event.target;

    setPatient((previous) => ({
      ...previous,
      [name]: value,
    }));

    setMessage("");
  };

  const handleFileChange = (event, fileType) => {
    const file = event.target.files[0];

    if (!file) return;

    const isXray = fileType === "xray";

    const validTypes = isXray
      ? ["image/png", "image/jpeg"]
      : ["application/pdf"];

    if (!validTypes.includes(file.type)) {
      setMessage(
        isXray
          ? "Please select a PNG or JPG image."
          : "Please select a valid PDF document."
      );
      setMessageType("error");
      event.target.value = "";
      return;
    }

    if (isXray) {
      setXrayFile(file);
    } else {
      setPdfFile(file);
    }

    setMessage("");
  };

  const removeFile = (fileType) => {
    if (fileType === "xray") {
      setXrayFile(null);
    } else {
      setPdfFile(null);
    }

    setMessage("");
  };

  const handleSubmit = (event) => {
    event.preventDefault();

    if (!patient.patientId.trim()) {
      setMessage("Please enter the Patient ID.");
      setMessageType("error");
      return;
    }

    if (!xrayFile && !pdfFile) {
      setMessage("Please upload an X-ray image or a medical PDF.");
      setMessageType("error");
      return;
    }

    const submission = {
      patient: {
        ...patient,
        age: patient.age ? Number(patient.age) : null,
      },
      xrayFile: xrayFile?.name || null,
      pdfFile: pdfFile?.name || null,
    };

    console.log("Patient submission:", submission);

    setMessage("Patient information submitted successfully!");
    setMessageType("success");
  };

  const formatFileSize = (size) => {
    return (size / (1024 * 1024)).toFixed(2) + " MB";
  };

  return (
    <div className="dashboard">
      <header className="dashboard-header">
        <div className="brand">
          <div className="brand-icon">
            <HeartPulse size={25} />
          </div>

          <div>
            <h1>Health<span>Sync</span></h1>
            <p>Multi-Agent Healthcare Assistant</p>
          </div>
        </div>

        <div className="status">
          <span className="status-dot"></span>
          System Ready
        </div>
      </header>

      <main className="dashboard-main">
        <section className="welcome-section">
          <div className="welcome-tag">
            <Activity size={14} />
            SMART MEDICAL ASSISTANCE
          </div>

          <h2>
            Better insights.
            <br />
            <span>Better healthcare.</span>
          </h2>

          <p>
            Bring patient information and medical documents together.
            Our multi-agent system helps organize medical data into
            a structured report.
          </p>

          <div className="welcome-note">
            <ShieldCheck size={17} />
            Secure medical information processing
          </div>
        </section>

        <form onSubmit={handleSubmit}>
          <section className="form-section">
            <div className="section-heading">
              <div className="section-icon patient-icon">
                <UserRound size={20} />
              </div>

              <div>
                <span className="section-number">01 / PATIENT DETAILS</span>
                <h3>Patient Information</h3>
                <p>Start by providing basic patient details.</p>
              </div>
            </div>

            <div className="form-grid">
              <div className="form-group">
                <label htmlFor="patientId">Patient ID *</label>
                <input
                  id="patientId"
                  type="text"
                  name="patientId"
                  placeholder="Enter patient ID"
                  value={patient.patientId}
                  onChange={handlePatientChange}
                  required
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
                  max="120"
                  value={patient.age}
                  onChange={handlePatientChange}
                />
              </div>

              <div className="form-group">
                <label htmlFor="sex">Sex</label>
                <select
                  id="sex"
                  name="sex"
                  value={patient.sex}
                  onChange={handlePatientChange}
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
                <input
                  id="medications"
                  type="text"
                  name="medications"
                  placeholder="e.g. Aspirin, Metformin"
                  value={patient.medications}
                  onChange={handlePatientChange}
                />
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

                <label
                  htmlFor="xray-upload"
                  className="upload-action"
                >
                  <UploadCloud size={17} />
                  Choose image
                </label>

                <input
                  id="xray-upload"
                  className="hidden-file-input"
                  type="file"
                  accept=".png,.jpg,.jpeg,image/png,image/jpeg"
                  onChange={(event) =>
                    handleFileChange(event, "xray")
                  }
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
                      onClick={() => removeFile("xray")}
                      aria-label="Remove X-ray file"
                    >
                      <X size={16} />
                    </button>
                  </div>
                )}

                <span className="file-hint">PNG or JPG</span>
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

                <label
                  htmlFor="pdf-upload"
                  className="upload-action"
                >
                  <UploadCloud size={17} />
                  Choose PDF
                </label>

                <input
                  id="pdf-upload"
                  className="hidden-file-input"
                  type="file"
                  accept=".pdf,application/pdf"
                  onChange={(event) =>
                    handleFileChange(event, "pdf")
                  }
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
                      onClick={() => removeFile("pdf")}
                      aria-label="Remove PDF file"
                    >
                      <X size={16} />
                    </button>
                  </div>
                )}

                <span className="file-hint">PDF documents only</span>
              </div>
            </div>
          </section>

          <div className="form-footer">
            <div className="privacy-note">
              <ShieldCheck size={17} />
              <span>Your files are not uploaded yet.</span>
            </div>

            <button type="submit" className="submit-button">
              Submit Information
              <ArrowRight size={18} />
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

        <div className="medical-disclaimer">
          <Stethoscope size={17} />
          <p>
            For research and educational decision support only.
            This system does not provide medical diagnoses.
          </p>
        </div>
      </main>

      <footer>
        <p>HealthSync © 2026 · Multi-Agent Healthcare Assistant</p>
      </footer>
    </div>
  );
}

export default App;
