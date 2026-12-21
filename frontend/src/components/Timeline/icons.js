import { Activity, AlertTriangle, CheckCircle2, FileText, FlaskConical, Image as ImageIcon, Pencil, Pill, ScanLine, UserPlus } from "lucide-react";

const MAP = {
  user: UserPlus, file: FileText, image: ImageIcon, flask: FlaskConical, scan: ScanLine,
  pill: Pill, alert: AlertTriangle, activity: Activity, edit: Pencil, check: CheckCircle2,
};

export function TypeIcon({ name, size = 14 }) {
  const Icon = MAP[name] || FileText;
  return <Icon size={size} aria-hidden="true" />;
}
