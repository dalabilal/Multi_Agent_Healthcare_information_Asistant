
import { Check, ChevronLeft, ChevronRight } from "lucide-react";
import "./PatientWizard.css";

const DEFAULT_STEPS = [
  { title: "Select Patient", description: "Choose a patient" },
  { title: "Patient Information", description: "Review patient details" },
  { title: "Upload Files", description: "Add medical documents" },
  { title: "Review & Analyze", description: "Confirm your information" },
  { title: "Results & Reports", description: "View analysis results" },
];

export default function PatientWizard({
  currentStep,
  onStepChange,
  children,
  isSubmitting = false,
  canContinue = true,
  onNext,
  showNext = true,
  nextLabel = "Next",
  steps = DEFAULT_STEPS,
}) {
  const goToNextStep = () => {
    if (!canContinue || isSubmitting) return;

    if (onNext) {
      onNext();
      return;
    }

    if (currentStep < steps.length - 1) {
      onStepChange(currentStep + 1);
    }
  };

  const goToPreviousStep = () => {
    if (currentStep > 0 && !isSubmitting) {
      onStepChange(currentStep - 1);
    }
  };

  const progress =
    steps.length > 1
      ? (currentStep / (steps.length - 1)) * 100
      : 0;

  return (
    <section className="patient-wizard">
      <div className="wizard-heading">
        <div>
          <span className="wizard-eyebrow">PATIENT WORKFLOW</span>
          <h2>
            {steps[currentStep]?.title === "Patient Information"
              ? "New Patient"
              : "Medical Analysis"}
          </h2>
          <p>Complete each step to prepare the patient analysis.</p>
        </div>

        <span className="wizard-step-count">
          Step {currentStep + 1} of {steps.length}
        </span>
      </div>

      <div className="wizard-steps">
        {steps.map((step, index) => {
          const isCompleted = index < currentStep;
          const isActive = index === currentStep;

          return (
            <div
              className={`wizard-step ${
                isActive ? "active" : ""
              } ${isCompleted ? "completed" : ""}`}
              key={step.title}
            >
              <div className="wizard-step-indicator">
                {isCompleted ? <Check size={16} /> : index + 1}
              </div>

              <div className="wizard-step-text">
                <strong>{step.title}</strong>
                <span>{step.description}</span>
              </div>
            </div>
          );
        })}
      </div>

      <div className="wizard-progress-track">
        <div
          className="wizard-progress-fill"
          style={{ width: `${progress}%` }}
        />
      </div>

      <div className="wizard-content">{children}</div>

      <div className="wizard-navigation">
        <button
          type="button"
          className="wizard-back-button"
          onClick={goToPreviousStep}
          disabled={currentStep === 0 || isSubmitting}
        >
          <ChevronLeft size={18} />
          Back
        </button>

        {showNext && (
          <button
            type="button"
            className="wizard-next-button"
            onClick={goToNextStep}
            disabled={!canContinue || isSubmitting}
          >
            {nextLabel}
            <ChevronRight size={18} />
          </button>
        )}
      </div>
    </section>
  );
}
