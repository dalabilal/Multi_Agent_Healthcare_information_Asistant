import { AlertTriangle, CheckCircle2, HelpCircle } from "lucide-react";
import { formatLabel } from "../../utils/format";
import { Badge, Empty } from "../common/Common";

export const DOCTOR_NOTE =
  "This is based on a reference interaction dataset. Please review it with your doctor or pharmacist — the doctor’s assessment decides what to do.";

const GROUPS = [
  { key: "interaction_found", title: "Possible interactions", tone: "danger", icon: AlertTriangle },
  { key: "not_evaluated", title: "Could not be checked", tone: "muted", icon: HelpCircle },
  { key: "no_interaction_found", title: "No interaction recorded", tone: "ok", icon: CheckCircle2 },
];

function DrugCard({ item }) {
  const a = formatLabel(item.drug_a);
  const b = formatLabel(item.drug_b);
  const differs = (input, name) => input && input.toLowerCase() !== String(name).toLowerCase();
  const entered = [differs(item.drug_a_input, item.drug_a) && item.drug_a_input,
    differs(item.drug_b_input, item.drug_b) && item.drug_b_input].filter(Boolean);
  const status = item.evaluation_status;

  return (
    <li className={`drug-card drug-${status}`}>
      {status === "interaction_found" ? (
        <>
          <div className="drug-warning-head">
            <AlertTriangle size={20} />
            <strong className="wrap">A possible interaction was found between {a} and {b}</strong>
            {item.severity && <Badge tone="danger" title="Severity as recorded in the source dataset">Severity: {formatLabel(item.severity)}</Badge>}
          </div>
          {item.description && <p className="wrap">{item.description}</p>}
          <p className="doctor-note" role="note">{DOCTOR_NOTE}</p>
        </>
      ) : (
        <>
          <div className="drug-pair"><strong className="wrap">{a} + {b}</strong></div>
          {status === "no_interaction_found" ? (
            <p>No interaction recorded in the dataset for this pair (this does not guarantee safety).</p>
          ) : (
            <p>
              We could not check this pair because one or both medicines were not found in the interaction dataset.
              This does not mean the combination is safe.
            </p>
          )}
          {item.reason && item.reason !== item.description && <p className="muted wrap">{item.reason}</p>}
        </>
      )}
      {entered.length > 0 && <small className="muted wrap">Entered as: {entered.map((e) => `“${e}”`).join(", ")}</small>}
      {item.dataset && <small className="muted">Source dataset: {item.dataset}</small>}
    </li>
  );
}

export default function DrugList({ interactions }) {
  if (!interactions?.length) {
    return (
      <Empty art="pills" title="No medicine pairs were checked">
        Add at least two medicines to the profile, or upload a report that lists them.
      </Empty>
    );
  }
  return (
    <div className="drug-groups">
      <p className="score-note">
        “No interaction recorded” only means the dataset has nothing for the pair. It does not mean the combination is safe.
      </p>
      {GROUPS.map((g) => {
        const items = interactions.filter((i) => i.evaluation_status === g.key);
        if (!items.length) return null;
        const Icon = g.icon;
        return (
          <section key={g.key} aria-label={g.title} className="drug-group">
            <h5><Icon size={15} /> {g.title} <Badge tone={g.tone}>{items.length}</Badge></h5>
            <ul className="scroll-region drug-scroll" data-testid={`drug-scroll-${g.key}`}>
              {items.map((item, i) => <DrugCard key={`${item.drug_a}-${item.drug_b}-${i}`} item={item} />)}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
