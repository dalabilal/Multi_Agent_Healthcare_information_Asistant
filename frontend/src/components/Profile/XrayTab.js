import { Microscope } from "lucide-react";
import { Card, Empty } from "../common/Common";
import XrayPanel from "../Analysis/XrayPanel";
import RunSelector from "./RunSelector";
import { formatDate } from "../../utils/format";

export function RunScoped({ title, icon, analysis, children, emptyHint, art }) {
  const { runs, selectedRunId, setSelectedRunId, detail } = analysis;
  const report = detail.data?.report;
  return (
    <Card title={title} icon={icon}
      actions={<RunSelector runs={runs.data} selectedRunId={selectedRunId} onSelect={setSelectedRunId} />}>
      {!selectedRunId && <Empty art={art} title="No completed analysis yet">{emptyHint}</Empty>}
      {selectedRunId && detail.loading && <p className="muted" role="status">Loading analysis…</p>}
      {selectedRunId && detail.error && <p className="form-error" role="alert">{detail.error.message}</p>}
      {report && (
        <>
          <p className="muted">From analysis of {formatDate(detail.data.completed_at || detail.data.created_at)}</p>
          {children(report)}
        </>
      )}
    </Card>
  );
}

export default function XrayTab({ analysis }) {
  return (
    <RunScoped title="Chest X-ray" icon={<Microscope size={18} />} analysis={analysis} art="xray"
      emptyHint="Upload a chest X-ray in the Files tab, then click “Analyze this patient”.">
      {(report) => <XrayPanel xrayResults={report.xray_results} runId={report.run_id || analysis.selectedRunId} />}
    </RunScoped>
  );
}
