
"use client";

import {
  useCallback,
  useEffect,
  useState,
  type FormEvent,
} from "react";

import engineApi, {
  type EngineeringWorkflow,
} from "@/lib/engine-api";

interface Props {
  repositoryId: number;
}

type WorkflowAction =
  | "approve"
  | "execute-next"
  | "execute"
  | "reconcile"
  | "resume"
  | "retry";

function formatStatus(value: string) {
  return value.replaceAll("_", " ");
}

export default function WorkflowWorkspace({
  repositoryId,
}: Props) {
  const [requirement, setRequirement] = useState("");
  const [workflows, setWorkflows] =
    useState<EngineeringWorkflow[]>([]);

  const [selected, setSelected] =
    useState<EngineeringWorkflow | null>(null);

  const [reviewed, setReviewed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const loadWorkflows = useCallback(async () => {
    try {
      const items = await engineApi.listWorkflows(
        repositoryId
      );

      setWorkflows(items);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to load workflows."
      );
    } finally {
      setLoading(false);
    }
  }, [repositoryId]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadWorkflows();
    }, 0);

    return () => window.clearTimeout(timer);
  }, [loadWorkflows]);

  function updateWorkflow(workflow: EngineeringWorkflow) {
    setSelected(workflow);

    setWorkflows((previous) => [
      workflow,
      ...previous.filter(
        (item) => item.workflow_id !== workflow.workflow_id
      ),
    ]);
  }

  async function createWorkflow(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    if (busy || !requirement.trim()) return;

    setBusy(true);
    setError("");
    setMessage("");
    setReviewed(false);

    try {
      const workflow = await engineApi.createWorkflow(
        repositoryId,
        requirement.trim()
      );

      updateWorkflow(workflow);
      setRequirement("");

      setMessage(
        "Engineering plan created. Review it before approval."
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to create engineering workflow."
      );
    } finally {
      setBusy(false);
    }
  }

  async function openWorkflow(workflowId: number) {
    if (busy) return;

    setBusy(true);
    setError("");
    setMessage("");
    setReviewed(false);

    try {
      const workflow =
        await engineApi.getWorkflow(workflowId);

      if (workflow.repository_id !== repositoryId) {
        throw new Error(
          "Workflow belongs to another repository."
        );
      }

      updateWorkflow(workflow);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to open workflow."
      );
    } finally {
      setBusy(false);
    }
  }

  async function performAction(
    action: WorkflowAction,
    taskId?: number
  ) {
    if (!selected || busy) return;

    if (action === "approve" && !reviewed) return;

    if (
      action === "approve" &&
      !window.confirm(
        "Approve this engineering plan? Individual code modifications still require separate approval."
      )
    ) {
      return;
    }

    if (
      action === "execute" &&
      !window.confirm(
        "Execute available workflow tasks until completion, failure or required approval?"
      )
    ) {
      return;
    }

    setBusy(true);
    setError("");
    setMessage("");

    const id = selected.workflow_id;

    try {
      const latest = await engineApi.getWorkflow(id);

      if (
        latest.repository_id !== repositoryId ||
        latest.status !== selected.status ||
        latest.updated_at !== selected.updated_at
      ) {
        updateWorkflow(latest);
        setReviewed(false);

        throw new Error(
          "Workflow changed. Review the latest state before continuing."
        );
      }

      let result: EngineeringWorkflow;

      switch (action) {
        case "approve":
          result = await engineApi.approveWorkflow(id);
          break;

        case "execute-next":
          result = await engineApi.executeNextTask(id);
          break;

        case "execute":
          result = await engineApi.executeWorkflow(id);
          break;

        case "reconcile":
          result = await engineApi.reconcileWorkflow(id);
          break;

        case "resume":
          result = await engineApi.resumeWorkflow(id);
          break;

        case "retry":
          if (taskId === undefined) {
            throw new Error("Task ID is required.");
          }

          result = await engineApi.retryWorkflowTask(
            id,
            taskId
          );
          break;
      }

      updateWorkflow(result);
      setReviewed(false);

      setMessage(
        `Workflow status: ${formatStatus(result.status)}`
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Workflow operation failed."
      );
    } finally {
      setBusy(false);
    }
  }

  function downloadReport() {
    if (!selected?.final_report) return;

    const blob = new Blob(
      [JSON.stringify(selected.final_report, null, 2)],
      { type: "application/json" }
    );

    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");

    anchor.href = url;
    anchor.download =
      `engineos-workflow-${selected.workflow_id}-report.json`;

    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();

    window.setTimeout(() => {
      URL.revokeObjectURL(url);
    }, 1000);
  }

  const executable =
    selected?.status === "approved" ||
    selected?.status === "running";

  const taskRunning = selected?.tasks.some(
    (task) => task.status === "running"
  );

  const progress = Math.min(
    100,
    Math.max(0, selected?.progress ?? 0)
  );

  const report = selected?.final_report;

  const securityFindings = Array.isArray(
    report?.security_findings
  )
    ? report.security_findings
    : [];

  const testResults = Array.isArray(report?.test_results)
    ? report.test_results.filter((item: unknown) => {
        if (!item || typeof item !== "object") {
          return false;
        }

        const result = item as Record<string, unknown>;

        return (
          typeof result.passed === "boolean" &&
          typeof result.exit_code === "number" &&
          typeof result.timed_out === "boolean"
        );
      })
    : [];

  return (
    <section
      className="panel workflow-workspace"
      id="engineering-workflows"
    >
      <div className="panel-heading">
        <div>
          <span className="modification-eyebrow">
            AI ENGINEERING AUTOMATION
          </span>

          <h2>Engineering Workflows</h2>

          <p>
            Transform requirements into controlled,
            executable engineering plans.
          </p>
        </div>

        <button
          type="button"
          className="subtle-button"
          disabled={busy}
          onClick={() => void loadWorkflows()}
        >
          Refresh workflows
        </button>
      </div>

      {error && (
        <p
          className="project-message project-error"
          role="alert"
        >
          {error}
        </p>
      )}

      {message && (
        <p className="project-message" role="status">
          {message}
        </p>
      )}

      <form
        className="project-create-form"
        onSubmit={createWorkflow}
      >
        <h3>New engineering requirement</h3>

        <textarea
          required
          rows={5}
          maxLength={12000}
          disabled={busy}
          aria-label="Engineering requirement"
          placeholder="Describe the feature, bug fix, security review or engineering task you want to complete..."
          value={requirement}
          onChange={(event) =>
            setRequirement(event.target.value)
          }
        />

        <small>
          {requirement.length} / 12000 characters
        </small>

        <button
          type="submit"
          className="primary-button"
          disabled={busy || !requirement.trim()}
        >
          {busy ? "Processing..." : "Generate engineering plan"}
        </button>
      </form>

      <div className="workflow-list">
        <h3>Saved workflows</h3>

        {loading && <p>Loading workflows...</p>}

        {!loading && workflows.length === 0 && (
          <p className="project-empty">
            No engineering workflows created yet.
          </p>
        )}

        {workflows.map((workflow) => (
          <button
            key={workflow.workflow_id}
            type="button"
            disabled={busy}
            className={
              "workflow-list-item " +
              (
                selected?.workflow_id === workflow.workflow_id
                  ? "workflow-selected"
                  : ""
              )
            }
            onClick={() =>
              void openWorkflow(workflow.workflow_id)
            }
          >
            <strong>
              #{workflow.workflow_id} — {workflow.objective}
            </strong>

            <span>
              {formatStatus(workflow.status)}
              {" · "}
              {workflow.completed_tasks}/{workflow.total_tasks}
              {" tasks"}
            </span>
          </button>
        ))}
      </div>

      {selected && (
        <div className="workflow-detail">
          <div className="panel-heading">
            <div>
              <h3>{selected.objective}</h3>

              <p>
                Workflow #{selected.workflow_id}
                {" · "}
                {formatStatus(selected.status)}
              </p>
            </div>

            <button
              type="button"
              className="subtle-button"
              disabled={busy}
              onClick={() =>
                void openWorkflow(selected.workflow_id)
              }
            >
              Refresh state
            </button>
          </div>

          <div className="workflow-progress">
            <div>
              <strong>{progress}% complete</strong>

              <span>
                {selected.completed_tasks} of{" "}
                {selected.total_tasks} tasks
              </span>
            </div>

            <progress
              value={progress}
              max={100}
              aria-label="Workflow progress"
            />
          </div>

          <div className="workflow-requirement">
            <h4>Original requirement</h4>
            <p>{selected.requirement}</p>
          </div>

          <details open>
            <summary>Original engineering plan</summary>
            <p className="workflow-notice">
              This is the original planning snapshot.
              Current execution status appears in the
              Engineering tasks section below.
            </p>

            <pre className="modification-code">
              {JSON.stringify(selected.plan, null, 2)}
            </pre>
          </details>

          {selected.status === "planned" &&
            selected.approval_required && (
              <label className="modification-confirm">
                <input
                  type="checkbox"
                  checked={reviewed}
                  disabled={busy}
                  onChange={(event) =>
                    setReviewed(event.target.checked)
                  }
                />

                <span>
                  I have reviewed the engineering plan,
                  tasks, dependencies and acceptance criteria.
                </span>
              </label>
            )}

          <div className="workflow-actions">
            {selected.status === "planned" &&
              selected.approval_required && (
                <button
                  type="button"
                  className="primary-button"
                  disabled={busy || !reviewed}
                  onClick={() =>
                    void performAction("approve")
                  }
                >
                  Approve engineering plan
                </button>
              )}

            {executable && !taskRunning && (
              <>
                <button
                  type="button"
                  className="primary-button"
                  disabled={busy}
                  onClick={() =>
                    void performAction("execute-next")
                  }
                >
                  Execute next task
                </button>

                <button
                  type="button"
                  className="subtle-button"
                  disabled={busy}
                  onClick={() =>
                    void performAction("execute")
                  }
                >
                  Execute available tasks
                </button>
              </>
            )}

            {selected.status === "awaiting_approval" && (
              <>
                <a
                  className="subtle-button"
                  href="#modification-review"
                >
                  Review code modifications
                </a>

                <button
                  type="button"
                  className="primary-button"
                  disabled={busy}
                  onClick={() =>
                    void performAction("reconcile")
                  }
                >
                  Reconcile approval status
                </button>
              </>
            )}

            {(executable ||
              selected.status === "awaiting_approval") &&
              !taskRunning && (
                <button
                  type="button"
                  className="subtle-button"
                  disabled={busy}
                  onClick={() =>
                    void performAction("resume")
                  }
                >
                  Resume workflow
                </button>
              )}
          </div>

          {selected.status === "awaiting_approval" && (
            <p className="workflow-notice">
              Review and approve the saved code proposals
              in Modification Review. After validation,
              reconcile the workflow before continuing.
            </p>
          )}

          {taskRunning && (
            <p className="workflow-notice">
              A task is marked as running. Refresh its
              state before starting additional work.
            </p>
          )}

          {busy && (
            <p role="status" className="workflow-notice">
              ENGINEOS is processing the operation.
              Planning and execution may take some time.
            </p>
          )}

          <h3>Engineering tasks</h3>

          <div className="workflow-tasks">
            {selected.tasks.map((task) => (
              <article
                key={task.task_id}
                className="workflow-task"
              >
                <div className="workflow-task-heading">
                  <strong>
                    {task.position}. {task.title}
                  </strong>

                  <span
                    className={
                      `modification-status status-${task.status}`
                    }
                  >
                    {formatStatus(task.status)}
                  </span>
                </div>

                <p>{task.description}</p>

                <div className="workflow-task-meta">
                  <span>
                    Stage: {formatStatus(task.stage)}
                  </span>

                  <span>
                    Attempts: {task.attempts}
                  </span>

                  <span>
                    Dependencies:{" "}
                    {task.dependencies.length
                      ? task.dependencies.join(", ")
                      : "None"}
                  </span>
                </div>

                <details>
                  <summary>Acceptance criteria</summary>

                  <ul>
                    {task.acceptance_criteria.map(
                      (criterion, index) => (
                        <li
                          key={index}
                          style={{
                            color: "inherit",
                            opacity: 1,
                            whiteSpace: "normal",
                            overflowWrap: "anywhere",
                          }}
                        >
                          {typeof criterion === "string"
                            ? criterion
                            : JSON.stringify(criterion)}
                        </li>
                      )
                    )}
                  </ul>
                </details>

                {task.error_message && (
                  <p className="project-error" role="alert">
                    {task.error_message}
                  </p>
                )}

                {task.result && (
                  <details>
                    <summary>Task execution result</summary>

                    <pre className="modification-code">
                      {JSON.stringify(task.result, null, 2)}
                    </pre>
                  </details>
                )}

                {task.status === "failed" &&
                  selected.status === "failed" &&
                  task.attempts < 3 && (
                    <button
                      type="button"
                      className="subtle-button"
                      disabled={busy}
                      onClick={() =>
                        void performAction(
                          "retry",
                          task.task_id
                        )
                      }
                    >
                      Retry failed task
                    </button>
                  )}
              </article>
            ))}
          </div>

          <div className="workflow-report">
            <div className="panel-heading">
              <div>
                <h3>Engineering report</h3>
                <p>Recorded execution and validation results.</p>
              </div>

              {report && (
                <button
                  type="button"
                  className="subtle-button"
                  onClick={downloadReport}
                >
                  Download JSON report
                </button>
              )}
            </div>

            {!report ? (
              <p className="project-empty">
                No engineering report is available yet.
              </p>
            ) : (
              <>
                <div className="repository-summary">
                  <article className="metric-card">
                    <p className="metric-label">
                      Completed tasks
                    </p>
                    <strong>{selected.completed_tasks}</strong>
                  </article>

                  <article className="metric-card">
                    <p className="metric-label">
                      Recorded security findings
                    </p>
                    <strong>{securityFindings.length}</strong>
                  </article>

                  <article className="metric-card">
                    <p className="metric-label">
                      Recorded test results
                    </p>
                    <strong>{testResults.length}</strong>
                  </article>
                </div>

                <details open>
                  <summary>Security findings</summary>

                  <pre className="modification-code">
                    {securityFindings.length
                      ? JSON.stringify(
                          securityFindings,
                          null,
                          2
                        )
                      : "No findings recorded. This does not establish that the repository is secure."}
                  </pre>
                </details>

                <details open>
                  <summary>Test execution results</summary>

                  <pre className="modification-code">
                    {testResults.length
                      ? JSON.stringify(testResults, null, 2)
                      : "No test execution results recorded."}
                  </pre>
                </details>

                <details>
                  <summary>Modification and recovery details</summary>

                  <pre className="modification-code">
                    {JSON.stringify(
                      {
                        modification_ids:
                          report.modification_ids,
                        corrective_modification_ids:
                          report.corrective_modification_ids,
                        recovery_reports:
                          report.recovery_reports,
                      },
                      null,
                      2
                    )}
                  </pre>
                </details>

                <details>
                  <summary>Complete engineering report</summary>

                  <pre className="modification-code">
                    {JSON.stringify(report, null, 2)}
                  </pre>
                </details>
              </>
            )}
          </div>
        </div>
      )}

      <p className="agent-safety-note">
        Engineering plan approval does not authorize
        automatic code modification. Every code proposal
        requires separate review and approval.
      </p>
    </section>
  );
}