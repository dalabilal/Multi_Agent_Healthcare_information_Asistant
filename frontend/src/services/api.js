// All network access lives here. Components never call fetch directly and
// the backend remains the only place with business logic.

export const API_URL = (
  process.env.REACT_APP_API_URL || "http://127.0.0.1:8000"
).replace(/\/$/, "");

export class ApiError extends Error {
  constructor(status, detail, fallback) {
    const text =
      typeof detail === "string"
        ? detail
        : detail?.message || fallback || "Request failed.";
    super(text);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.code = typeof detail === "object" && detail ? detail.code : undefined;
  }
}

function validationMessage(detail) {
  // FastAPI 422 -> list of {loc, msg}
  if (Array.isArray(detail)) {
    return detail
      .map((d) => `${(d.loc || []).slice(1).join(".") || "input"}: ${d.msg}`)
      .join("; ");
  }
  return detail;
}

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, options);
  } catch {
    throw new ApiError(
      0,
      "Could not reach the server. Check that the backend is running.",
    );
  }

  if (!response.ok) {
    let detail = null;
    try {
      detail = (await response.json()).detail;
    } catch {
      /* no JSON body */
    }
    throw new ApiError(
      response.status,
      validationMessage(detail),
      `Request failed (${response.status}).`,
    );
  }

  if (response.status === 204) return null;
  return response.json();
}

const json = (method, body) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

const enc = encodeURIComponent;
const P = (id) => `/patients/${enc(id)}`;

export const api = {
  health: () => request("/health"),

  // patients
  listPatients: (search) =>
    request(`/patients${search ? `?search=${enc(search)}` : ""}`),
  createPatient: (payload, confirmDuplicate = false) =>
    request(
      `/patients${confirmDuplicate ? "?confirm_duplicate=true" : ""}`,
      json("POST", payload),
    ),
  getPatient: (id) => request(P(id)),
  updatePatient: (id, payload) => request(P(id), json("PATCH", payload)),
  deletePatient: (id) => request(P(id), { method: "DELETE" }),

  // files
  listFiles: (id) => request(`${P(id)}/files`),
  getFile: (id, fileId) => request(`${P(id)}/files/${enc(fileId)}`),
  uploadFile: (id, file) => {
    const form = new FormData();
    form.append("file", file);
    return request(`${P(id)}/files`, { method: "POST", body: form });
  },
  deleteFile: (id, fileId) =>
    request(`${P(id)}/files/${enc(fileId)}`, { method: "DELETE" }),
  acknowledgeIdentity: (id, fileId) =>
    request(`${P(id)}/files/${enc(fileId)}/acknowledge-identity`, {
      method: "POST",
    }),

  // analysis
  validateAnalysis: (id, fileIds) =>
    request(`${P(id)}/validate`, json("POST", { file_ids: fileIds || null })),
  startAnalysis: (id, fileIds) =>
    request(`${P(id)}/analyses`, json("POST", { file_ids: fileIds || null })),
  runStatus: (runId) => request(`/analysis/${enc(runId)}/status`),
  listAnalyses: (id) => request(`${P(id)}/analyses`),
  getAnalysis: (id, runId) => request(`${P(id)}/analyses/${enc(runId)}`),

  // views
  overview: (id) => request(`${P(id)}/overview`),
  timeline: (id, { order = "desc", eventType } = {}) =>
    request(
      `${P(id)}/timeline?order=${order}${
        eventType ? `&event_type=${enc(eventType)}` : ""
      }`,
    ),
  changes: (id) => request(`${P(id)}/changes`),
  resolveChange: (id, changeId, action) =>
    request(
      `${P(id)}/changes/${enc(changeId)}/resolve`,
      json("POST", { action }),
    ),
  evidence: (id, { category, verification } = {}) => {
    const q = new URLSearchParams();
    if (category) q.set("category", category);
    if (verification) q.set("verification", verification);
    const s = q.toString();
    return request(`${P(id)}/evidence${s ? `?${s}` : ""}`);
  },
  chat: (id, question, history = []) => request(`${P(id)}/chat`, json("POST", { question, history })),
  chatStatus: () => request("/chat/status"),

  // reports
  async downloadReportPdf(reportId) {
    let response;
    try {
      response = await fetch(`${API_URL}/reports/${enc(reportId)}/pdf`);
    } catch {
      throw new ApiError(0, "Could not reach the server.");
    }
    if (!response.ok) {
      let detail = null;
      try {
        detail = (await response.json()).detail;
      } catch {
        /* ignore */
      }
      throw new ApiError(
        response.status,
        detail,
        "Could not download the PDF report.",
      );
    }
    const blob = await response.blob();
    if (blob.type && blob.type !== "application/pdf") {
      throw new ApiError(502, "The server did not return a valid PDF file.");
    }
    const disposition = response.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename="?([^";]+)"?/i);
    return { blob, filename: match?.[1] || `healthcare_report_${reportId}.pdf` };
  },
};

// URLs used directly by <img> / <a>
export const urls = {
  artifact: (runId, name) =>
    `${API_URL}/analysis/${enc(runId)}/artifacts/${enc(name)}`,
  fileContent: (patientId, fileId) =>
    `${API_URL}${P(patientId)}/files/${enc(fileId)}/content`,
  pageImage: (patientId, fileId, page, highlight) =>
    `${API_URL}${P(patientId)}/files/${enc(fileId)}/pages/${page}/image${
      highlight ? `?highlight=${enc(highlight.slice(0, 160))}` : ""
    }`,
};
