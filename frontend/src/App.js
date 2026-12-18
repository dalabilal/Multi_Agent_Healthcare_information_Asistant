
import { useEffect, useState } from "react";
import { Stethoscope } from "lucide-react";
import Header from "./components/Header/Header";
import Welcome from "./components/Welcome/Welcome";
import PatientForm from "./components/PatientForm/PatientForm";
import AnalysisProgress from "./components/AnalysisProgress/AnalysisProgress";
import MedicalQuestion from "./components/MedicalQuestion/MedicalQuestion";
import ReportDisplay from "./components/Report/ReportDisplay";
import "./App.css";

const API_URL =
  process.env.REACT_APP_API_URL || "http://127.0.0.1:8000";

function parseList(value) {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function App() {
  const [patient, setPatient] = useState({
    patientId: "",
    age: "",
    sex: "",
    medications: "",
    medicalConditions: "",
    allergies: "",
    medicalHistory: "",
  });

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
  };

  const removeFile = (fileType) => {
    if (fileType === "xray") {
      setXrayFile(null);
    } else {
      setPdfFile(null);
    }

    setMessage("");
  };

  const formatFileSize = (size) => {
    return (size / (1024 * 1024)).toFixed(2) + " MB";
  };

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
    const enteredPatientId = patient.patientId.trim();

    if (enteredPatientId) {
      const response = await fetch(
        `${API_URL}/patients/${encodeURIComponent(enteredPatientId)}`
      );

      if (!response.ok) {
        throw new Error(
          response.status === 404
            ? "Patient ID was not found. Leave it empty to create a new patient."
            : await getErrorMessage(response)
        );
      }

      return response.json();
    }

    const payload = {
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

  const handleSubmit = async (event) => {
    event.preventDefault();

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

      let xrayId = null;

      if (xrayFile) {
        setMessage("Uploading X-ray image...");

        const xrayData = await uploadFile(
          xrayFile,
          "/xray/upload"
        );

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

      const medications = parseList(patient.medications);

      const analysisPayload = {
        patient_id: patientData.patient_id,
        xray_id: xrayId,
        document_ids: documentIds,
        medications,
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
    } catch (error) {
      setMessage(error.message || "Something went wrong.");
      setMessageType("error");
    } finally {
      setIsSubmitting(false);
    }
  };

  // Poll workflow status and retrieve the final report when completed.
  useEffect(() => {
    if (!runId) return;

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
                throw new Error(
                  await getErrorMessage(reportResponse)
                );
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
  }, [runId]);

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

  const activePatientId =
    patient.patientId.trim() ||
    analysisStatus?.patient_id ||
    report?.patient_id ||
    "";

  return (
    <div className="dashboard">
      <Header />

      <main className="dashboard-main">
        <Welcome />

        <PatientForm
          patient={patient}
          onPatientChange={handlePatientChange}
          xrayFile={xrayFile}
          pdfFile={pdfFile}
          onFileChange={handleFileChange}
          onRemoveFile={removeFile}
          formatFileSize={formatFileSize}
          isSubmitting={isSubmitting}
          message={message}
          messageType={messageType}
          onSubmit={handleSubmit}
        />

        <AnalysisProgress
          analysisStatus={analysisStatus}
          runId={runId}
        />

        <MedicalQuestion
          apiUrl={API_URL}
          patientId={activePatientId}
        />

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
