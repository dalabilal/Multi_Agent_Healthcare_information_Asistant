// Test helpers: a tiny fetch router so components run against realistic API payloads.
import { API_URL } from "./services/api";

export function makeResponse(body, status = 200, headers = {}) {
  const isBlob = body instanceof Blob;
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: (k) => headers[k] ?? headers[k.toLowerCase()] ?? null },
    json: async () => body,
    blob: async () => (isBlob ? body : new Blob([JSON.stringify(body)], { type: "application/json" })),
  };
}

// routes: [[METHOD, RegExp-or-string, handler(match, {url, options, body}) => body | {status, body}]]
export function mockFetch(routes) {
  const calls = [];
  global.fetch = jest.fn(async (url, options = {}) => {
    const method = (options.method || "GET").toUpperCase();
    const path = String(url).replace(API_URL, "");
    calls.push({ method, path, options });
    for (const [m, pattern, handler] of routes) {
      if (m !== method) continue;
      const match = typeof pattern === "string" ? (path === pattern ? [path] : null) : path.match(pattern);
      if (!match) continue;
      const body = options.body && typeof options.body === "string" ? JSON.parse(options.body) : options.body;
      const out = typeof handler === "function" ? await handler(match, { url: path, options, body }) : handler;
      if (out && typeof out === "object" && "__status" in out) {
        return makeResponse(out.body, out.__status, out.headers);
      }
      return makeResponse(out);
    }
    return makeResponse({ detail: `No mock for ${method} ${path}` }, 404);
  });
  global.fetch.calls = calls;
  return calls;
}

export const reply = (status, body, headers) => ({ __status: status, body, headers });

export const PID = "PT-20260101-AAAA11";

export const patient = {
  patient_id: PID, full_name: "Maria Santos", age: 54, sex: "Female",
  medical_conditions: ["Type 2 diabetes"], medications: ["Metformin 500 mg", "Losartan 50 mg"],
  allergies: ["Penicillin"], lab_results: [], medical_history: ["Appendectomy 2010"],
};

export const stage = (key, title, status = "completed", message = "ok") => ({
  key, title, status, duration_seconds: 0.12, message, details: {},
});

export const PIPELINE = [
  stage("upload", "Upload", "completed", "Received chest.png"),
  stage("validation", "Validation", "completed", "224x224 grayscale PNG"),
  stage("preprocessing", "Preprocessing", "completed", "Resized and normalized"),
  stage("inference", "Model inference", "completed", "DenseNet121 forward pass"),
  stage("explainability", "Grad-CAM", "completed", "Heatmap for Cardiomegaly"),
  stage("final", "Final result", "completed", "Scores stored"),
];

export const report = {
  report_id: "rep_1", patient_id: PID, run_id: "run_1",
  generated_at: "2026-03-02T10:00:00Z",
  patient_summary: "Maria Santos, 54, female.", report_summary: "One report and one X-ray were analyzed.",
  alerts: ["Interaction found: Apixaban + Bivalirudin"],
  input_files: [{ file_id: "f1", filename: "lab_report_march.pdf", kind: "document", identity_status: "not_verified" }],
  changes: [], medical_evidence: [], limitations: ["Only the first page was OCR-ed."],
  disclaimer: "Research use only.",
  document_findings: [{
    document_id: "f1", filename: "lab_report_march.pdf", status: "completed", ocr_used: false,
    medications: [{ value: "Losartan 100 mg", source_page: 1, status: "active" }],
    conditions: [], lab_values: [{ name: "glucose", value: "150", unit: "mg/dL", reference_range: "70-99", flag: "high" }],
    uncertain_fields: [], ignored_items: ["PT-20260101-AAAA11"],
  }],
  xray_results: [{
    image_id: "x1", filename: "chest.png", model_name: "densenet121-res224-all", model_version: "torchxrayvision",
    status: "completed", predicted_label: "Cardiomegaly", limitations: ["Not for diagnosis."],
    labels: [{ label: "Cardiomegaly", score: 0.61 }, { label: "Pneumonia", score: 0.12 }],
    pipeline: PIPELINE,
    explainability: {
      method: "Grad-CAM", target_layer: "features.denseblock4", target_label: "Cardiomegaly",
      status: "completed", note: "Highlighted regions influenced the model's score.",
      artifacts: [
        { kind: "original", name: "x1_original.png" },
        { kind: "heatmap", name: "x1_heatmap.png" },
        { kind: "overlay", name: "x1_overlay.png" },
      ],
    },
  }],
  drug_interactions: [
    { drug_a: "apixaban", drug_b: "bivalirudin", evaluation_status: "interaction_found", interaction_found: true,
      severity: "major", description: "Increased bleeding risk.", dataset: "drugbank-test" },
    { drug_a: "losartan", drug_b: "metformin", evaluation_status: "no_interaction_found", interaction_found: null,
      description: null, dataset: "drugbank-test" },
    { drug_a: "metformin", drug_b: "xyzcillin", evaluation_status: "not_evaluated", interaction_found: null,
      reason: "xyzcillin is not in the dataset." },
  ],
  agent_statuses: [{ agent_name: "document_agent", status: "completed", execution_time_seconds: 0.4 }],
};

export const run = {
  run_id: "run_1", patient_id: PID, status: "completed", report_id: "rep_1",
  created_at: "2026-03-02T09:59:00Z", updated_at: "2026-03-02T10:00:00Z", completed_at: "2026-03-02T10:00:00Z",
  input_files: [{ file_id: "f1", filename: "lab_report_march.pdf", kind: "document" }],
  agents: [
    { agent_name: "document_agent", status: "completed", duration_seconds: 0.4 },
    { agent_name: "xray_agent", status: "completed", duration_seconds: 1.2 },
  ],
  completed_agents: [], skipped_agents: [], failed_agents: [], error: null,
};

export const runDetail = { ...run, findings: [], changes: [], report };

export const overview = {
  patient, file_counts: { documents: 1, xrays: 1 },
  medications: {
    current_saved: ["Metformin 500 mg", "Losartan 50 mg"],
    mentioned_in_documents: [{ finding_id: "m1", label: "Losartan", dose: "100 mg", frequency: null, filename: "lab_report_march.pdf", page: 1, in_saved_profile: true, status: "active", date: "2026-03-01" }],
    historical: [{ finding_id: "m2", label: "Warfarin", status: "discontinued", filename: "old_report.pdf", page: 2, date: "2025-01-01" }],
    note: "Medications found in documents are not assumed active until you confirm them.",
  },
  allergies: { saved: ["Penicillin"], mentioned_in_documents: [] },
  conditions: { saved: ["Type 2 diabetes"], mentioned_in_documents: [] },
  medical_history: ["Appendectomy 2010"],
  latest_labs: [{
    finding_id: "l1", name: "glucose", value: "150", unit: "mg/dL", reference_range: "70-99", flag: "high",
    date: "2026-03-01", filename: "lab_report_march.pdf", page: 1,
    previous: { message: "Glucose increased from 126 to 150 mg/dL (+24)." },
  }],
  latest_xray: { run_id: "run_1", filename: "chest.png", top_scores: [{ label: "Cardiomegaly", score: 0.61 }], note: "Model scores are not diagnoses or calibrated probabilities." },
  drug_interactions: { report_id: "rep_1", found: [{ drug_a: "apixaban", drug_b: "bivalirudin", severity: "major" }], not_evaluated: 1, no_interaction_found: 1 },
  recent_changes: [{ change_id: "c1", change_type: "dose_change", message: "Losartan changed from 50 mg to 100 mg." }],
  analyses: [{ run_id: "run_1", status: "completed", created_at: "2026-03-02T09:59:00Z" }],
  pending_reviews: { pending_changes: 1, uncertain_findings: 2, identity_not_verified: [{ file_id: "f1", filename: "lab_report_march.pdf", status: "not_verified" }] },
};

export const files = [
  { file_id: "f1", patient_id: PID, kind: "document", filename: "lab_report_march.pdf", size_bytes: 20480, uploaded_at: "2026-03-01T08:00:00Z",
    identity_status: "not_verified", document_patient_id: null, exam_date: "2026-03-01", warnings: [], page_count: 2 },
  { file_id: "f2", patient_id: PID, kind: "xray", filename: "chest.png", size_bytes: 120000, uploaded_at: "2026-03-01T08:05:00Z",
    identity_status: "not_verified", warnings: [{ code: "low_resolution", severity: "warning", blocking: false, message: "Image is small; it will be upscaled." }] },
];

export const timeline = [
  { event_id: "e2", event_type: "analysis_run", event_date: "2026-03-02T10:00:00+00:00", date_source: "recorded", title: "Analysis completed", description: "Run run_1", source_name: null },
  { event_id: "e1", event_type: "lab_results", event_date: "2026-03-01T00:00:00+00:00", date_source: "document_date", title: "Lab results recorded", description: "Glucose 150 mg/dL", source_name: "lab_report_march.pdf" },
];

export const evidence = [
  { finding_id: "fd1", category: "lab_result", label: "glucose", details: { value: "150", unit: "mg/dL" }, excerpt: "Glucose 150 mg/dL", page_number: 1,
    file_id: "f1", filename: "lab_report_march.pdf", confidence: 0.9, verification_status: "verified_from_source", observed_date: "2026-03-01", can_view_source: true, source_kind: "document" },
  { finding_id: "fd2", category: "xray_prediction", label: "Cardiomegaly", details: {}, excerpt: null, page_number: null,
    file_id: "f2", filename: "chest.png", confidence: null, verification_status: "model_prediction", observed_date: "2026-03-02", can_view_source: false, source_kind: "model_output" },
];

export function baseRoutes(extra = []) {
  return [
    ...extra,
    ["GET", "/health", { status: "ok" }],
    ["GET", /^\/patients(\?search=.*)?$/, () => [patient]],
    ["GET", `/patients/${PID}`, patient],
    ["GET", `/patients/${PID}/overview`, overview],
    ["GET", /\/timeline/, timeline],
    ["GET", `/patients/${PID}/files`, files],
    ["GET", `/patients/${PID}/analyses`, [run]],
    ["GET", `/patients/${PID}/analyses/run_1`, runDetail],
    ["GET", /\/evidence/, evidence],
    ["GET", `/patients/${PID}/changes`, []],
    ["GET", /\/files\/f1$/, { ...files[0], page_count: 2 }],
  ];
}
