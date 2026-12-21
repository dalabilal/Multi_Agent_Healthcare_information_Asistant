export function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(String(value));
  return date.toLocaleString(undefined, dateOnly
    ? { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" }
    : { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function formatDay(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleDateString(undefined, {
    year: "numeric", month: "short", day: "numeric", timeZone: "UTC",
  });
}

export function formatLabel(value) {
  if (value === null || value === undefined || value === "") return "—";
  return String(value)
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatScore(score) {
  return `${(Number(score) * 100).toFixed(1)}%`;
}

export function formatBytes(bytes) {
  if (bytes == null) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function parseList(text = "") {
  return text
    .split(/[\n,;]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export const VERIFICATION = {
  verified_from_source: { label: "Verified from source", tone: "ok" },
  extracted_with_uncertainty: { label: "Extracted with uncertainty", tone: "warn" },
  not_independently_verified: { label: "Not independently verified", tone: "muted" },
  model_prediction: { label: "Model prediction", tone: "info" },
  not_evaluated: { label: "Not evaluated", tone: "muted" },
};

export const IDENTITY = {
  not_verified: { label: "Not independently verified", tone: "muted" },
  verified: { label: "ID matches this patient", tone: "ok" },
  conflict: { label: "ID conflict – review required", tone: "danger" },
  conflict_acknowledged: { label: "Conflict reviewed by user", tone: "warn" },
};

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
const ALLOWED = /\.(pdf|png|jpe?g)$/i;

// Cheap client-side pre-check; the server remains the authority.
export function checkUploadFile(file) {
  if (!file) return "No file selected.";
  if (!ALLOWED.test(file.name)) {
    return `"${file.name}" is not supported. Upload a PDF report or a PNG/JPEG X-ray.`;
  }
  if (file.size === 0) return `"${file.name}" is empty.`;
  if (file.size > MAX_UPLOAD_BYTES) {
    return `"${file.name}" is larger than 10 MB.`;
  }
  return null;
}

export function initials(name) {
  const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  return (parts[0][0] + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}

// Stable accent colour per patient so avatars are recognisable.
const AVATAR_COLORS = ["#329b8d", "#5b7fd6", "#e98a72", "#8c6bd0", "#d9a13b", "#3a8fb7"];
export function avatarColor(seed) {
  const s = String(seed || "");
  let h = 0;
  for (let i = 0; i < s.length; i += 1) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return AVATAR_COLORS[h % AVATAR_COLORS.length];
}
