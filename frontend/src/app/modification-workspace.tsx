
"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

import {
  engineApi,
  listRepositoryModifications,
  getModificationReview,
  type ModificationSummary,
  type ModificationReview,
  type ModificationResult,
} from "../lib/engine-api";

interface Props {
  projectId: number;
  repositoryId: number;
}

type ModificationAction =
  | "approve"
  | "reject"
  | "rollback"
  | "resolve";

export default function ModificationWorkspace({
  projectId,
  repositoryId,
}: Props) {
  const [modifications, setModifications] =
    useState<ModificationSummary[]>([]);

  const [selected, setSelected] =
    useState<ModificationReview | null>(null);

  const [result, setResult] =
    useState<ModificationResult | null>(null);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [reviewed, setReviewed] = useState(false);
  const [error, setError] = useState("");

  const [view, setView] = useState<
    "diff" | "original" | "proposed"
  >("diff");

  const modificationRequestVersion = useRef(0);

  const loadModifications = useCallback(async () => {
    const requestVersion =
      ++modificationRequestVersion.current;
    try {
      const items = await listRepositoryModifications(
        projectId,
        repositoryId,
      );

      if (
        requestVersion === modificationRequestVersion.current
      ) {
        setModifications(items);
      }
    } catch (err) {
      if (
        requestVersion === modificationRequestVersion.current
      ) {
        setError(
          err instanceof Error
            ? err.message
            : "Unable to load modifications.",
        );
      }
    } finally {
      if (
        requestVersion === modificationRequestVersion.current
      ) {
        setLoading(false);
      }
    }
  }, [projectId, repositoryId]);

  useEffect(() => {
    let active = true;
    let timer: number | undefined;

    async function poll() {
      if (!active) return;

      if (!busy && !document.hidden) {
        await loadModifications();
      }

      if (active) {
        timer = window.setTimeout(poll, 10000);
      }
    }

    timer = window.setTimeout(poll, 0);

    function invalidateRequests() {
      modificationRequestVersion.current++;
    }

    return () => {
      active = false;
      invalidateRequests();
      window.clearTimeout(timer);
    };
  }, [loadModifications, busy]);

  async function openReview(modificationId: number) {
    if (busy) return;

    setBusy(true);
    setError("");
    setReviewed(false);
    setSelected(null);
    setResult(null);
    setView("diff");

    try {
      const review = await getModificationReview(
        projectId,
        repositoryId,
        modificationId,
      );

      setSelected(review);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to load modification review.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function performAction(
    action: ModificationAction,
  ) {
    if (!selected || busy) return;

    if (
      action === "approve" &&
      (
        !reviewed ||
        selected.status !== "prepared" ||
        !selected.approval_required
      )
    ) {
      return;
    }

    if (
      action === "reject" &&
      (
        selected.status !== "prepared" ||
        !selected.approval_required
      )
    ) {
      return;
    }

    const confirmation =
      action === "approve"
        ? `Apply the reviewed changes to ${selected.file_path} and run validation?`
        : action === "reject"
          ? `Reject proposal #${selected.modification_id}? The proposal will not be applied.`
          : action === "rollback"
            ? `Roll back modification #${selected.modification_id}?`
            : "Resolve the recovery state for this modification?";

    if (!window.confirm(confirmation)) return;

    setBusy(true);
    setError("");
    setResult(null);
    setReviewed(false);

    const modificationId = selected.modification_id;

    try {
      const latest = await getModificationReview(
        projectId,
        repositoryId,
        modificationId,
      );

      if (
        latest.status !== selected.status ||
        latest.updated_at !== selected.updated_at ||
        latest.diff !== selected.diff ||
        latest.original_content !==
          selected.original_content ||
        latest.proposed_content !==
          selected.proposed_content ||
        latest.approval_required !==
          selected.approval_required
      ) {
        setSelected(latest);

        throw new Error(
          "Modification state changed. Review it again before continuing.",
        );
      }

      let response: ModificationResult;

      if (action === "approve") {
        response = await engineApi.approveModification(
          projectId,
          repositoryId,
          modificationId,
        );
      } else if (action === "reject") {
        response = await engineApi.rejectModification(
          projectId,
          repositoryId,
          modificationId,
        );
      } else if (action === "rollback") {
        response = await engineApi.rollbackModification(
          projectId,
          repositoryId,
          modificationId,
        );
      } else {
        response = await engineApi.resolveRecovery(
          projectId,
          repositoryId,
          modificationId,
        );
      }

      setResult(response);

      const updated = await getModificationReview(
        projectId,
        repositoryId,
        modificationId,
      );

      setSelected(updated);

      await loadModifications();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Modification action failed.",
      );

      await loadModifications();
    } finally {
      setBusy(false);
    }
  }

  const activeRecovery =
    selected?.recovery_status === "pending" ||
    selected?.recovery_status === "generating";

  const canApprove =
    selected?.status === "prepared" &&
    selected.approval_required;

  const canRollback =
    selected !== null &&
    [
      "applied",
      "validated",
      "validation_failed",
    ].includes(selected.status) &&
    !activeRecovery;

  const canResolve =
    selected?.status === "validation_failed" &&
    [
      "pending",
      "generating",
      "error",
      "prepared",
    ].includes(selected.recovery_status);

  const correctiveProposal = selected
    ? modifications.find(
        (item) =>
          item.parent_modification_id ===
          selected.modification_id,
      )
    : undefined;

  const displayedCode = selected
    ? view === "original"
      ? selected.original_content
      : view === "proposed"
        ? selected.proposed_content
        : selected.diff
    : "";

  return (
    <section
      className="modification-workspace"
      id="modification-review"
    >
      <div className="modification-heading">
        <div>
          <span className="modification-eyebrow">
            CONTROLLED CODE CHANGES
          </span>

          <h2>Modification Review</h2>

          <p>
            Review, approve, validate and recover
            repository changes.
          </p>
        </div>

        <button
          type="button"
          disabled={busy}
          onClick={() => void loadModifications()}
        >
          Refresh
        </button>
      </div>

      <div className="modification-metrics">
        <div>
          <span>Total proposals</span>
          <strong>{modifications.length}</strong>
        </div>

        <div>
          <span>Awaiting approval</span>
          <strong>
            {
              modifications.filter(
                (item) =>
                  item.status === "prepared" &&
                  item.approval_required,
              ).length
            }
          </strong>
        </div>

        <div>
          <span>Validated</span>
          <strong>
            {
              modifications.filter(
                (item) => item.status === "validated",
              ).length
            }
          </strong>
        </div>

        <div>
          <span>Validation failed</span>
          <strong>
            {
              modifications.filter(
                (item) =>
                  item.status === "validation_failed",
              ).length
            }
          </strong>
        </div>
      </div>

      {error && (
        <div role="alert" className="modification-error">
          {error}
        </div>
      )}

      {loading && <p>Loading saved modifications...</p>}

      {!loading && modifications.length === 0 && (
        <div className="modification-empty">
          <h3>No code proposals yet</h3>

          <p>
            Ask the AI engineering agent to prepare
            a code modification. Saved proposals will
            appear here automatically.
          </p>
        </div>
      )}

      <div className="modification-list">
        {modifications.map((item) => (
          <button
            key={item.modification_id}
            type="button"
            disabled={busy}
            className={
              "modification-item " +
              (
                selected?.modification_id ===
                item.modification_id
                  ? "modification-selected"
                  : ""
              )
            }
            onClick={() =>
              void openReview(item.modification_id)
            }
          >
            <div>
              <strong>{item.file_path}</strong>

              <small>
                Proposal #{item.modification_id}
                {item.is_new_file ? " · New file" : ""}
                {item.recovery_attempt > 0
                  ? ` · Recovery ${item.recovery_attempt}`
                  : ""}
              </small>
            </div>

            <span
              className={
                `modification-status status-${item.status}`
              }
            >
              {item.status.replaceAll("_", " ")}
            </span>
          </button>
        ))}
      </div>

      {selected && (
        <div className="modification-detail">
          <div className="modification-heading">
            <div>
              <h3>{selected.file_path}</h3>

              <p>
                Proposal #{selected.modification_id}
                {" · "}
                {selected.status.replaceAll("_", " ")}
              </p>
            </div>

            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void openReview(selected.modification_id)
              }
            >
              Reload review
            </button>
          </div>

          <div className="modification-metadata">
            <span>
              Type:{" "}
              {selected.is_new_file
                ? "New file"
                : "Existing file"}
            </span>

            <span>
              Recovery:{" "}
              {selected.recovery_status.replaceAll(
                "_",
                " ",
              )}
            </span>

            <span>
              Recovery attempt:{" "}
              {selected.recovery_attempt}
            </span>

            {selected.parent_modification_id !== null && (
              <span>
                Parent proposal: #
                {selected.parent_modification_id}
              </span>
            )}
          </div>

          <div className="modification-tabs">
            {(["diff", "original", "proposed"] as const)
              .map((tab) => (
                <button
                  key={tab}
                  type="button"
                  className={view === tab ? "active" : ""}
                  onClick={() => setView(tab)}
                >
                  {tab === "diff"
                    ? "Code diff"
                    : tab === "original"
                      ? "Original code"
                      : "Proposed code"}
                </button>
              ))}
          </div>

          <pre className="modification-code">
            {displayedCode
              ? displayedCode.split("\n").map(
                  (line, index) => (
                    <span
                      key={index}
                      className={
                        view === "diff"
                          ? line.startsWith("+") &&
                            !line.startsWith("+++")
                            ? "diff-added"
                            : line.startsWith("-") &&
                              !line.startsWith("---")
                              ? "diff-removed"
                              : ""
                          : ""
                      }
                    >
                      {line}
                      {"\n"}
                    </span>
                  ),
                )
              : "No content."}
          </pre>

          {canApprove && (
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
                I have reviewed the proposed code
                changes and authorize this modification.
              </span>
            </label>
          )}

          <div className="modification-actions">
            {canApprove && (
              <button
                type="button"
                className="modification-approve"
                disabled={busy || !reviewed}
                onClick={() =>
                  void performAction("approve")
                }
              >
                Approve and validate
              </button>
            )}

            {canApprove && (
              <button
                type="button"
                className="modification-reject"
                disabled={busy}
                onClick={() =>
                  void performAction("reject")
                }
              >
                Reject proposal
              </button>
            )}

            {canRollback && (
              <button
                type="button"
                className="modification-rollback"
                disabled={busy}
                onClick={() =>
                  void performAction("rollback")
                }
              >
                Roll back changes
              </button>
            )}

            {canResolve && (
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  void performAction("resolve")
                }
              >
                Resolve recovery
              </button>
            )}

            {correctiveProposal && (
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  void openReview(
                    correctiveProposal.modification_id,
                  )
                }
              >
                Review corrective proposal #
                {correctiveProposal.modification_id}
              </button>
            )}
          </div>

          {busy && (
            <p role="status">
              Processing request. Please wait...
            </p>
          )}

          {activeRecovery && (
            <p className="modification-notice">
              Recovery is pending or generating.
              Refresh to check its current state.
              Resolve recovery only when necessary.
            </p>
          )}

          {result && (
            <div className="modification-result">
              <h3>Operation result</h3>

              <p>
                Status:{" "}
                {result.status.replaceAll("_", " ")}
              </p>

              {result.validation && (
                <details open>
                  <summary>
                    Validation and recovery results
                  </summary>

                  <pre className="modification-code">
                    {JSON.stringify(
                      result.validation,
                      null,
                      2,
                    )}
                  </pre>
                </details>
              )}

              <details>
                <summary>Complete operation response</summary>

                <pre className="modification-code">
                  {JSON.stringify(result, null, 2)}
                </pre>
              </details>
            </div>
          )}
        </div>
      )}

      <p className="modification-notice">
        Code proposals do not modify repository files
        until explicitly approved. Validation results
        are reported by the backend.
      </p>
    </section>
  );
}
