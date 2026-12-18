
import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  FileText,
  Plus,
  RefreshCw,
  Stethoscope,
  UserRound,
} from "lucide-react";

import Header from "./components/Header/Header";
import Welcome from "./components/Welcome/Welcome";
import PatientDashboard from "./components/PatientDashboard/PatientDashboard";
import PatientWizard from "./components/PatientWizard/PatientWizard";
import PatientInformationStep from "./components/PatientWizard/PatientInformationStep";
import UploadFilesStep from "./components/PatientWizard/UploadFilesStep";
import ReviewAnalysisStep from "./components/PatientWizard/ReviewAnalysisStep";
import AnalysisProgress from "./components/AnalysisProgress/AnalysisProgress";
import MedicalQuestion from "./components/MedicalQuestion/MedicalQuestion";
import ReportDisplay from "./components/Report/ReportDisplay";

import "./App.css";

const API_URL =
  process.env.REACT_APP_API_URL || "http://127.0.0.1:8000";

const emptyPatient = {
  patientId: "",
  fullName: "",
  age: "",
  sex: "",
  medications: "",
  medicalConditions: "",
  allergies: "",
  medicalHistory: "",
};

const newPatientSteps = [
  { title: "Patient Information", description: "Enter patient details" },
  { title: "Upload Files", description: "Add medical documents" },
  { title: "Review & Analyze", description: "Confirm information" },
  { title: "Results & Reports", description: "View analysis results" },
];

const existingPatientSteps = [
  { title: "Upload Files", description: "Add medical documents" },
  { title: "Review & Analyze", description: "Confirm information" },
  { title: "Results & Reports", description: "View analysis results" },
];

function parseList(value = "") {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function toPatientForm(patient) {
  return {
    patientId: patient.patient_id,
    fullName: patient.full_name || "",
    age: patient.age ?? "",
    sex: patient.sex ?? "",
    medications: (patient.medications || []).join(", "),
    medicalConditions: (patient.medical_conditions || []).join(", "),
    allergies: (patient.allergies || []).join(", "),
    medicalHistory: (patient.medical_history || []).join(", "),
  };
}

function App() {
  const [patients, setPatients] = useState([]);
  const [isLoadingPatients, setIsLoadingPatients] = useState(true);
  const [patientsError, setPatientsError] = useState("");

  const [view, setView] = useState("dashboard");
  const [wizardMode, setWizardMode] = useState("new");

  const [selectedPatient, setSelectedPatient] = useState(null);
  const [patientAnalyses, setPatientAnalyses] = useState([]);
  const [isLoadingAnalyses, setIsLoadingAnalyses] = useState(false);
  const [analysesError, setAnalysesError] = useState("");

  const [currentStep, setCurrentStep] = useState(0);
  const [patient, setPatient] = useState({ ...emptyPatient });

  const [xrayFile, setXrayFile] = useState(null);
  const [pdfFile, setPdfFile] = useState(null);

  const [message, setMessage] = useState("");
  const [messageType, setMessageType] = useState("");

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [runId, setRunId] = useState(null);
  const [analysisStatus, setAnalysisStatus] = useState(null);

  const [report, setReport] = useState(null);
  const [reportError, setReportError] = useState("");
  const [isLoadingReport, setIsLoadingReport] = useState(false);

  const [historicalReportMode, setHistoricalReportMode] = useState(false);

  const wizardSteps =
    wizardMode === "existing"
      ? existingPatientSteps
      : newPatientSteps;

  const reviewStep = wizardMode === "existing" ? 1 : 2;
  const resultsStep = wizardSteps.length - 1;

  const loadPatients = useCallback(async () => {
    setIsLoadingPatients(true);
    setPatientsError("");

    try {
      const response = await fetch(`${API_URL}/patients`);

      if (!response.ok) {
        throw new Error(
          `Unable to load patients. Status: ${response.status}`
        );
      }

      setPatients(await response.json());
    } catch (error) {
      setPatientsError(error.message || "Unable to load patients.");
    } finally {
      setIsLoadingPatients(false);
    }
  }, []);

  useEffect(() => {
    loadPatients();
  }, [loadPatients]);

  const getErrorMessage = async (response) => {
    try {
      const data = await response.json();

      if (typeof data.detail === "string") {
        return data.detail;
      }

      return JSON.stringify(data.detail || data);
    } catch {
      return `Request failed with status ${response.status}`;
    }
  };

  const resetAnalysis = () => {
    setMessage("");
    setMessageType("");
    setRunId(null);
    setAnalysisStatus(null);
    setReport(null);
    setReportError("");
    setIsLoadingReport(false);
    setHistoricalReportMode(false);
  };

  const loadPatientAnalyses = async (patientId) => {
    setIsLoadingAnalyses(true);
    setAnalysesError("");
    setPatientAnalyses([]);

    try {
      const response = await fetch(
        `${API_URL}/patients/${encodeURIComponent(patientId)}/analyses`
      );

      if (!response.ok) {
        throw new Error(await getErrorMessage(response));
      }

      setPatientAnalyses(await response.json());
    } catch (error) {
      setAnalysesError(
        error.message || "Unable to load patient analyses."
      );
    } finally {
      setIsLoadingAnalyses(false);
    }
  };

  const handleSelectPatient = async (selected) => {
    setSelectedPatient(selected);
    setPatient(toPatientForm(selected));

    setXrayFile(null);
    setPdfFile(null);
    resetAnalysis();

    setView("profile");
    await loadPatientAnalyses(selected.patient_id);
  };

  const handleAddPatient = () => {
    setSelectedPatient(null);
    setPatient({ ...emptyPatient });

    setXrayFile(null);
    setPdfFile(null);
    resetAnalysis();

    setWizardMode("new");
    setCurrentStep(0);
    setView("wizard");
  };

  const handleStartNewAnalysis = () => {
    if (!selectedPatient) return;

    setPatient(toPatientForm(selectedPatient));
    setXrayFile(null);
    setPdfFile(null);
    resetAnalysis();

    setWizardMode("existing");
    setCurrentStep(0);
    setView("wizard");
  };

  const handleBackToDashboard = () => {
    setView("dashboard");
    setSelectedPatient(null);
    setPatientAnalyses([]);
    setCurrentStep(0);
    resetAnalysis();
    loadPatients();
  };

  const handleBackToProfile = () => {
    setView("profile");
    setHistoricalReportMode(false);
    setReport(null);
    setReportError("");
    setIsLoadingReport(false);
    setAnalysisStatus(null);
    setRunId(null);
  };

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

    if (file.size > 10 * 1024 * 1024) {
      setMessage("File size must not exceed 10 MB.");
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
    setMessageType("");
  };

  const removeFile = (fileType) => {
    if (fileType === "xray") {
      setXrayFile(null);
    } else {
      setPdfFile(null);
    }

    setMessage("");
    setMessageType("");
  };

  const formatFileSize = (size) => {
    return (size / (1024 * 1024)).toFixed(2) + " MB";
  };

  const uploadFile = async (file, endpoint) => {
    const formData = new FormData();
    formData.append("file", file);

    const response = await fetch(`${API_URL}${endpoint}`, {
      method: "POST",
      body: formData,
    });

    if (!response.ok) {
      throw new Error(await getErrorMessage(response));
    }

    return response.json();
  };

  const getOrCreatePatient = async () => {
    if (wizardMode === "existing" && selectedPatient) {
      return selectedPatient;
    }

    const enteredPatientId = patient.patientId.trim();

    if (enteredPatientId) {
      const response = await fetch(
        `${API_URL}/patients/${encodeURIComponent(enteredPatientId)}`
      );

      if (!response.ok) {
        throw new Error(
          response.status === 404
            ? "Patient ID was not found."
            : await getErrorMessage(response)
        );
      }

      return response.json();
    }

    const payload = {
      full_name: patient.fullName.trim() || null,
      age: patient.age ? Number(patient.age) : null,
      sex: patient.sex || null,
      medications: parseList(patient.medications),
      medical_conditions: parseList(patient.medicalConditions),
      allergies: parseList(patient.allergies),
      medical_history: parseList(patient.medicalHistory),
    };

    const response = await fetch(`${API_URL}/patients`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      throw new Error(await getErrorMessage(response));
    }

    return response.json();
  };

  const handleSubmit = async () => {
    if (!xrayFile && !pdfFile) {
      setMessage("Please upload an X-ray image or a medical PDF.");
      setMessageType("error");
      return;
    }

    if (
      patient.age &&
      (Number(patient.age) < 0 || Number(patient.age) > 130)
    ) {
      setMessage("Please enter a valid age between 0 and 130.");
      setMessageType("error");

      if (wizardMode === "new") {
        setCurrentStep(0);
      }

      return;
    }

    setIsSubmitting(true);
    setMessage("");
    setRunId(null);
    setAnalysisStatus(null);
    setReport(null);
    setReportError("");
    setIsLoadingReport(false);

    try {
      setMessage("Preparing patient information...");
      setMessageType("success");

      const patientData = await getOrCreatePatient();

      setSelectedPatient(patientData);
      setPatient(toPatientForm(patientData));

      let xrayId = null;

      if (xrayFile) {
        setMessage("Uploading X-ray image...");

        const xrayData = await uploadFile(xrayFile, "/xray/upload");
        xrayId = xrayData.xray_id;
      }

      const documentIds = [];

      if (pdfFile) {
        setMessage("Uploading medical document...");

        const documentData = await uploadFile(
          pdfFile,
          "/documents/upload"
        );

        documentIds.push(documentData.document_id);
      }

      setMessage("Starting medical analysis...");

      const analysisPayload = {
        patient_id: patientData.patient_id,
        xray_id: xrayId,
        document_ids: documentIds,
        medications: parseList(patientData.medications?.join(", ") || ""),
      };

      const response = await fetch(`${API_URL}/analysis/run`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(analysisPayload),
      });

      if (!response.ok) {
        throw new Error(await getErrorMessage(response));
      }

      const analysisData = await response.json();

      setRunId(analysisData.run_id);

      setAnalysisStatus({
        status: analysisData.status,
        patient_id: patientData.patient_id,
        completed_agents: [],
        skipped_agents: [],
        failed_agents: [],
      });

      setMessage(
        `Analysis started successfully! Patient ID: ${patientData.patient_id}`
      );
      setMessageType("success");

      setHistoricalReportMode(false);
      setCurrentStep(resultsStep);
      loadPatients();
    } catch (error) {
      setMessage(error.message || "Something went wrong.");
      setMessageType("error");
    } finally {
      setIsSubmitting(false);
    }
  };

  // Poll the active analysis and retrieve its final report.
  useEffect(() => {
    if (!runId || historicalReportMode) return;

    let cancelled = false;
    let timeoutId;

    const checkStatus = async () => {
      try {
        const response = await fetch(
          `${API_URL}/analysis/${runId}/status`
        );

        if (!response.ok) {
          throw new Error(await getErrorMessage(response));
        }

        const data = await response.json();

        if (cancelled) return;

        setAnalysisStatus(data);

        if (data.status === "completed") {
          setMessage("Analysis completed successfully!");
          setMessageType("success");

          if (data.report_id) {
            setIsLoadingReport(true);
            setReportError("");

            try {
              const reportResponse = await fetch(
                `${API_URL}/reports/${encodeURIComponent(data.report_id)}`
              );

              if (!reportResponse.ok) {
                throw new Error(await getErrorMessage(reportResponse));
              }

              const reportData = await reportResponse.json();

              if (!cancelled) {
                setReport(reportData);
              }
            } catch (error) {
              if (!cancelled) {
                setReportError(
                  error.message || "Unable to load the report."
                );
              }
            } finally {
              if (!cancelled) {
                setIsLoadingReport(false);
              }
            }
          } else {
            setReportError(
              "The workflow completed without returning a report ID."
            );
          }

          return;
        }

        if (data.status === "failed") {
          setMessage(data.error || "The analysis failed.");
          setMessageType("error");
          return;
        }

        timeoutId = setTimeout(checkStatus, 2000);
      } catch (error) {
        if (cancelled) return;

        setMessage(
          `Unable to check analysis status: ${error.message}`
        );
        setMessageType("error");

        timeoutId = setTimeout(checkStatus, 4000);
      }
    };

    checkStatus();

    return () => {
      cancelled = true;
      clearTimeout(timeoutId);
    };
  }, [runId, historicalReportMode]);

  const handleOpenHistoricalReport = async (analysis) => {
    if (!analysis.report_id) {
      setAnalysesError("This analysis does not have an available report.");
      return;
    }

    setHistoricalReportMode(true);
    setAnalysisStatus(analysis);
    setReport(null);
    setReportError("");
    setIsLoadingReport(true);
    setMessage("");
    setMessageType("");
    setRunId(null);
    setView("historical-report");

    try {
      const response = await fetch(
        `${API_URL}/reports/${encodeURIComponent(analysis.report_id)}`
      );

      if (!response.ok) {
        throw new Error(await getErrorMessage(response));
      }

      setReport(await response.json());
    } catch (error) {
      setReportError(error.message || "Unable to load the saved report.");
    } finally {
      setIsLoadingReport(false);
    }
  };

  const formatLabel = (value) => {
    return String(value || "")
      .replaceAll("_", " ")
      .replace(/\b\w/g, (letter) => letter.toUpperCase());
  };

  const formatScore = (score) => {
    if (typeof score !== "number") return "Not available";
    return `${(score * 100).toFixed(1)}%`;
  };

  const formatDate = (value) => {
    if (!value) return "Not available";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) return value;

    return date.toLocaleString();
  };

  const isValidAge =
    !patient.age ||
    (
      Number(patient.age) >= 0 &&
      Number(patient.age) <= 130
    );

  const canContinue =
    wizardMode === "new"
      ? (currentStep !== 0 || isValidAge) &&
        (currentStep !== 1 || Boolean(xrayFile || pdfFile))
      : currentStep !== 0 || Boolean(xrayFile || pdfFile);

  const renderReport = () => (
    <>
      {isLoadingReport && (
        <div className="review-section">
          <p>Loading report...</p>
        </div>
      )}

      <ReportDisplay
        apiUrl={API_URL}
        analysisStatus={analysisStatus}
        report={report}
        reportError={reportError}
        isLoadingReport={isLoadingReport}
        formatDate={formatDate}
        formatLabel={formatLabel}
        formatScore={formatScore}
      />

      {reportError && (
        <div className="form-feedback error">{reportError}</div>
      )}
    </>
  );

  return (
    <div className="dashboard">
      <Header />

      <main className="dashboard-main">
        <Welcome />

        {view === "dashboard" && (
          <PatientDashboard
            patients={patients}
            isLoading={isLoadingPatients}
            error={patientsError}
            onSelectPatient={handleSelectPatient}
            onAddPatient={handleAddPatient}
          />
        )}

        {view === "profile" && selectedPatient && (
          <>
            <button
              type="button"
              className="back-to-patients-button"
              onClick={handleBackToDashboard}
            >
              <ArrowLeft size={17} />
              Back to Patient Dashboard
            </button>

            <section className="form-section wizard-form-section">
              <div className="section-heading">
                <div className="section-icon patient-icon">
                  <UserRound size={20} />
                </div>

                <div>
                  <span className="section-number">PATIENT PROFILE</span>
                  <h3>
                    {selectedPatient.full_name || "Patient Profile"}
                  </h3>
                  <p>Patient ID: {selectedPatient.patient_id}</p>
                </div>
              </div>

              <div className="review-section">
                <h4>Personal Information</h4>

                <div className="review-summary-grid">
                  <div className="review-summary-item">
                    <span>Full Name</span>
                    <strong>
                      {selectedPatient.full_name || "Not provided"}
                    </strong>
                  </div>

                  <div className="review-summary-item">
                    <span>Patient ID</span>
                    <strong>{selectedPatient.patient_id}</strong>
                  </div>

                  <div className="review-summary-item">
                    <span>Age</span>
                    <strong>{selectedPatient.age ?? "Not provided"}</strong>
                  </div>

                  <div className="review-summary-item">
                    <span>Sex</span>
                    <strong>{selectedPatient.sex || "Not provided"}</strong>
                  </div>
                </div>
              </div>

              <div className="review-section">
                <h4>Medical Information</h4>

                <div className="review-medical-list">
                  <div>
                    <strong>Medical Conditions:</strong>{" "}
                    {(selectedPatient.medical_conditions || []).join(", ") ||
                      "None recorded"}
                  </div>

                  <div>
                    <strong>Medications:</strong>{" "}
                    {(selectedPatient.medications || []).join(", ") ||
                      "None recorded"}
                  </div>

                  <div>
                    <strong>Allergies:</strong>{" "}
                    {(selectedPatient.allergies || []).join(", ") ||
                      "None recorded"}
                  </div>

                  <div>
                    <strong>Medical History:</strong>{" "}
                    {(selectedPatient.medical_history || []).join(", ") ||
                      "None recorded"}
                  </div>
                </div>
              </div>

              <button
                type="button"
                className="wizard-next-button"
                onClick={handleStartNewAnalysis}
                marginTop="20px"
              >
                <Plus size={18} />
                Start New Analysis
              </button>
            </section>

            <section className="form-section wizard-form-section">
              <div className="section-heading">
                <div className="section-icon patient-icon">
                  <FileText size={20} />
                </div>

                <div>
                  <span className="section-number">PATIENT HISTORY</span>
                  <h3>Previous Analyses & Reports</h3>
                  <p>View saved analyses without uploading files again.</p>
                </div>
              </div>

              {isLoadingAnalyses && (
                <div className="review-section">
                  <p>Loading previous analyses...</p>
                </div>
              )}

              {analysesError && (
                <div className="form-feedback error">
                  {analysesError}
                </div>
              )}

              {!isLoadingAnalyses &&
                !analysesError &&
                patientAnalyses.length === 0 && (
                  <div className="review-section">
                    <p>No previous analyses found for this patient.</p>
                  </div>
                )}

              {!isLoadingAnalyses && patientAnalyses.length > 0 && (
                <div className="review-files">
                  {patientAnalyses.map((analysis) => (
                    <div className="review-file-item" key={analysis.run_id}>
                      <FileText size={22} />

                      <div>
                        <strong>
                          Analysis · {analysis.run_id}
                        </strong>

                        <span>
                          Status: {formatLabel(analysis.status)}
                        </span>

                        <span>
                          Created: {formatDate(analysis.created_at)}
                        </span>
                      </div>

                      {analysis.status === "completed" &&
                        analysis.report_id && (
                          <button
                            type="button"
                            className="wizard-next-button"
                            onClick={() =>
                              handleOpenHistoricalReport(analysis)
                            }
                          >
                            View Report
                          </button>
                        )}
                    </div>
                  ))}
                </div>
              )}

              <button
                type="button"
                className="wizard-back-button"
                style={{ marginTop: "18px" }}
                onClick={() =>
                  loadPatientAnalyses(selectedPatient.patient_id)
                }
                disabled={isLoadingAnalyses}
              >
                <RefreshCw size={16} />
                Refresh History
              </button>
            </section>

            <MedicalQuestion
              apiUrl={API_URL}
              patientId={selectedPatient.patient_id}
            />
          </>
        )}

        {view === "historical-report" && (
          <>
            <button
              type="button"
              className="back-to-patients-button"
              onClick={handleBackToProfile}
            >
              <ArrowLeft size={17} />
              Back to Patient Profile
            </button>

            <section className="form-section wizard-form-section">
              <div className="section-heading">
                <div className="section-icon patient-icon">
                  <FileText size={20} />
                </div>

                <div>
                  <span className="section-number">SAVED REPORT</span>
                  <h3>Previous Analysis Report</h3>
                  <p>
                    {selectedPatient?.full_name || "Patient"} ·{" "}
                    {selectedPatient?.patient_id}
                  </p>
                </div>
              </div>

              {renderReport()}
            </section>
          </>
        )}

        {view === "wizard" && (
          <>
            <button
              type="button"
              className="back-to-patients-button"
              onClick={() => {
                if (wizardMode === "existing") {
                  setView("profile");
                  resetAnalysis();
                } else {
                  handleBackToDashboard();
                }
              }}
            >
              <ArrowLeft size={17} />
              {wizardMode === "existing"
                ? "Back to Patient Profile"
                : "Back to Patient Dashboard"}
            </button>

            <PatientWizard
              currentStep={currentStep}
              onStepChange={setCurrentStep}
              isSubmitting={isSubmitting}
              canContinue={canContinue}
              steps={wizardSteps}
              showNext={currentStep < reviewStep}
              nextLabel={
                currentStep === reviewStep - 1
                  ? "Review Information"
                  : "Continue"
              }
            >
              {wizardMode === "new" && currentStep === 0 && (
                <PatientInformationStep
                  patient={patient}
                  onPatientChange={handlePatientChange}
                />
              )}

              {(
                (wizardMode === "new" && currentStep === 1) ||
                (wizardMode === "existing" && currentStep === 0)
              ) && (
                <>
                  <UploadFilesStep
                    xrayFile={xrayFile}
                    pdfFile={pdfFile}
                    onFileChange={handleFileChange}
                    onRemoveFile={removeFile}
                    formatFileSize={formatFileSize}
                  />

                  {message && (
                    <div className={`form-feedback ${messageType}`}>
                      {message}
                    </div>
                  )}
                </>
              )}

              {currentStep === reviewStep && (
                <>
                  <ReviewAnalysisStep
                    patient={patient}
                    xrayFile={xrayFile}
                    pdfFile={pdfFile}
                    onStartAnalysis={handleSubmit}
                    isSubmitting={isSubmitting}
                  />

                  {message && (
                    <div className={`form-feedback ${messageType}`}>
                      {message}
                    </div>
                  )}
                </>
              )}

              {currentStep === resultsStep && (
                <>
                  <AnalysisProgress
                    analysisStatus={analysisStatus}
                    runId={runId}
                  />

                  {message && (
                    <div className={`form-feedback ${messageType}`}>
                      {message}
                    </div>
                  )}

                  <MedicalQuestion
                    apiUrl={API_URL}
                    patientId={selectedPatient?.patient_id || ""}
                  />

                  {renderReport()}
                </>
              )}
            </PatientWizard>
          </>
        )}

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
