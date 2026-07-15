import React from "react";
import type { WorkflowStatus } from "../api/mappings";

const STEPS: { key: keyof WorkflowStatus["steps"]; label: string }[] = [
  { key: "upload", label: "Upload" },
  { key: "ingest", label: "Ingest" },
  { key: "map_columns", label: "Map Columns" },
  { key: "copy_to_target", label: "Copy to Target" },
  { key: "apply_scope", label: "Apply Scope" },
  { key: "enrich", label: "Enrich" },
];

type Props = {
  status: WorkflowStatus;
};

export function WorkflowStepper({ status }: Props) {
  const steps = status.steps;

  return (
    <div className="workflow-stepper">
      {STEPS.map((s, idx) => {
        const step = steps[s.key];
        const isDone = step.done;
        // First incomplete step is "active"
        const firstIncompleteIdx = STEPS.findIndex((x) => !steps[x.key].done);
        const isActive = idx === firstIncompleteIdx;

        return (
          <React.Fragment key={s.key}>
            {idx > 0 && (
              <div
                className={`workflow-stepper__connector ${
                  STEPS[idx - 1] && steps[STEPS[idx - 1].key].done
                    ? "workflow-stepper__connector--done"
                    : ""
                }`}
              />
            )}
            <div
              className={[
                "workflow-stepper__step",
                isDone ? "workflow-stepper__step--done" : "",
                isActive ? "workflow-stepper__step--active" : "",
                !isDone && !isActive ? "workflow-stepper__step--pending" : "",
              ]
                .filter(Boolean)
                .join(" ")}
              title={step.detail}
            >
              <div className="workflow-stepper__circle">
                {isDone ? "✓" : idx + 1}
              </div>
              <div className="workflow-stepper__label">{s.label}</div>
              {step.detail && (
                <div className="workflow-stepper__detail">{step.detail}</div>
              )}
            </div>
          </React.Fragment>
        );
      })}
    </div>
  );
}
