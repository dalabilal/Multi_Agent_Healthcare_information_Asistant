import { Pill } from "lucide-react";
import DrugList from "../Analysis/DrugList";
import { RunScoped } from "./XrayTab";

export default function DrugsTab({ analysis }) {
  return (
    <RunScoped title="Medicine safety check" icon={<Pill size={18} />} analysis={analysis} art="pills"
      emptyHint="Click “Analyze this patient” to check the patient’s medicines against each other.">
      {(report) => <DrugList interactions={report.drug_interactions} />}
    </RunScoped>
  );
}
