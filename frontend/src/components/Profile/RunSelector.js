import { formatDate } from "../../utils/format";

export default function RunSelector({ runs, selectedRunId, onSelect }) {
  const completed = (runs || []).filter((r) => r.status === "completed");
  if (!completed.length) return null;
  return (
    <label className="run-selector">
      <span>Analysis</span>
      <select value={selectedRunId || ""} onChange={(e) => onSelect(e.target.value)}>
        {completed.map((r) => (
          <option key={r.run_id} value={r.run_id}>
            {formatDate(r.completed_at || r.created_at)} · {r.run_id}
          </option>
        ))}
      </select>
    </label>
  );
}
