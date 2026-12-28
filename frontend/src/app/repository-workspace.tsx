
"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";

import engineApi, {
  type Repository,
  type JsonObject,
} from "@/lib/engine-api";

interface Props {
  projectId: number;
  onSelect?: (repository: Repository | null) => void;
}

function isStalled(repository: Repository) {
  const stamp = repository.updated_at;
  const utc = /Z$|[+-]\d\d:\d\d$/.test(stamp) ? stamp : stamp + "Z";
  return repository.status === "pending" && Date.now() - Date.parse(utc) >= 600000;
}

export default function RepositoryWorkspace({
  projectId,
  onSelect,
}: Props) {
  const [repositories, setRepositories] = useState<
    Repository[]
  >([]);

  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [branch, setBranch] = useState("main");
  const [language, setLanguage] = useState("");

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const [verification, setVerification] =
    useState<JsonObject | null>(null);

  const [selectedId, setSelectedId] =
    useState<number | null>(null);

  const repositoryRequestVersion = useRef(0);

  const loadRepositories = useCallback(async () => {
    const requestVersion =
      ++repositoryRequestVersion.current;
    try {
      const result =
        await engineApi.listRepositories(projectId);

      if (
        requestVersion === repositoryRequestVersion.current
      ) {
        setRepositories(result);
      }
    } catch (err) {
      if (
        requestVersion === repositoryRequestVersion.current
      ) {
        setError(
          err instanceof Error
            ? err.message
            : "Could not load repositories."
        );
      }
    } finally {
      if (
        requestVersion === repositoryRequestVersion.current
      ) {
        setLoading(false);
      }
    }
  }, [projectId]);

  const ingestionActive = repositories.some(
    (repository) =>
      ["pending", "cloning", "connected", "analyzing"]
        .includes(repository.status.toLowerCase()),
  );

  useEffect(() => {
    let active = true;
    let timer: number | undefined;

    async function poll() {
      if (!active) return;

      if (!document.hidden && !saving) {
        await loadRepositories();
      }

      if (active) {
        timer = window.setTimeout(
          poll,
          ingestionActive ? 5000 : 30000,
        );
      }
    }

    timer = window.setTimeout(poll, 0);

    function invalidateRequests() {
      repositoryRequestVersion.current++;
    }

    return () => {
      active = false;
      invalidateRequests();
      window.clearTimeout(timer);
    };
  }, [loadRepositories, ingestionActive, saving]);

  async function connectRepository(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    setError("");
    setMessage("");
    setSaving(true);

    try {
      const repositoryUrl = new URL(url.trim());

      if (repositoryUrl.protocol !== "https:") {
        throw new Error(
          "Enter a valid HTTPS repository URL."
        );
      }

      if (
        repositoryUrl.username ||
        repositoryUrl.password
      ) {
        throw new Error(
          "Do not include credentials in repository URLs."
        );
      }

      if (!name.trim() || !branch.trim()) {
        throw new Error(
          "Repository name and branch are required."
        );
      }

      await engineApi.createRepository(projectId, {
        name: name.trim(),
        url: repositoryUrl.toString(),
        default_branch: branch.trim(),
        language: language.trim() || null,
      });

      setName("");
      setUrl("");
      setBranch("main");
      setLanguage("");

      setMessage(
        "Repository submitted. Waiting for ingestion."
      );

      await loadRepositories();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Repository connection failed."
      );
    } finally {
      setSaving(false);
    }
  }

  async function verifyRepository(repositoryId: number) {
    setSaving(true);
    setError("");
    setMessage("");
    setVerification(null);

    try {
      const result =
        await engineApi.verifyRepository(repositoryId);

      setVerification(result);
      setMessage("Workspace verification completed.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Workspace verification failed."
      );
    } finally {
      setSaving(false);
    }
  }

  async function retryRepository(id: number) {
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await engineApi.retryRepository(id);
      setMessage("Repository queued for indexing.");
      await loadRepositories();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not retry indexing.");
    } finally {
      setSaving(false);
    }
  }

  async function deleteRepository(
    repository: Repository
  ) {
    const confirmed = window.confirm(
      `Remove "${repository.name}" from ENGINEOS? ` +
      "Its connected workspace and associated data may be deleted."
    );

    if (!confirmed) return;

    setSaving(true);
    setError("");
    setMessage("");

    try {
      await engineApi.deleteRepository(repository.id);

      if (selectedId === repository.id) {
        setSelectedId(null);
        onSelect?.(null);
      }

      setVerification(null);
      setMessage("Repository removed successfully.");

      await loadRepositories();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Could not remove repository."
      );
    } finally {
      setSaving(false);
    }
  }

  useEffect(() => {
    if (loading || saving || selectedId === null) {
      return;
    }

    const selected = repositories.find(
      (item) => item.id === selectedId
    );

    if (
      !selected ||
      selected.status.toLowerCase() !== "ready"
    ) {
      const timer = window.setTimeout(() => {
        setSelectedId(null);
        onSelect?.(null);
      }, 0);

      return () => window.clearTimeout(timer);
    }
  }, [repositories, selectedId, loading, saving, onSelect]);

  const readyCount = repositories.filter(
    (repository) =>
      repository.status.toLowerCase() === "ready"
  ).length;

  return (
    <section className="repository-workspace panel">
      <div className="panel-heading">
        <div>
          <h2>Repositories</h2>

          <p>
            Connect a public repository to analyze its code. Cloud tests support
            up to 100 Python files (1 MiB total) using pytest and the standard library.
          </p>
        </div>

        <button
          type="button"
          className="subtle-button"
          disabled={saving}
          onClick={() => void loadRepositories()}
        >
          Refresh
        </button>
      </div>

      <div className="repository-summary">
        <article className="metric-card">
          <p className="metric-label">
            Connected records
          </p>
          <strong>{repositories.length}</strong>
        </article>

        <article className="metric-card">
          <p className="metric-label">
            Ready for engineering
          </p>
          <strong>{readyCount}</strong>
        </article>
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
        onSubmit={connectRepository}
      >
        <h3>Connect a repository</h3>

        <label className="field-label" htmlFor="repo-name">
          Repository name
        </label>

        <input
          id="repo-name"
          required
          value={name}
          onChange={(event) =>
            setName(event.target.value)
          }
          placeholder="My Python application"
        />

        <label className="field-label" htmlFor="repo-url">
          Git repository URL
        </label>

        <input
          id="repo-url"
          type="url"
          required
          value={url}
          onChange={(event) =>
            setUrl(event.target.value)
          }
          placeholder="https://github.com/owner/repository.git"
        />

        <label
          className="field-label"
          htmlFor="repo-branch"
        >
          Default branch
        </label>

        <input
          id="repo-branch"
          required
          value={branch}
          onChange={(event) =>
            setBranch(event.target.value)
          }
          placeholder="main or master"
        />

        <label
          className="field-label"
          htmlFor="repo-language"
        >
          Primary language (optional)
        </label>

        <input
          id="repo-language"
          value={language}
          onChange={(event) =>
            setLanguage(event.target.value)
          }
          placeholder="Python, TypeScript, Java..."
        />

        <button
          type="submit"
          className="primary-button"
          disabled={saving}
        >
          {saving
            ? "Please wait..."
            : "Connect repository"}
        </button>
      </form>

      <div className="project-list">
        <h3>
          Your repositories ({repositories.length})
        </h3>

        {loading ? (
          <p className="project-empty">
            Loading repositories...
          </p>
        ) : repositories.length === 0 ? (
          <p className="project-empty">
            No repositories connected yet.
          </p>
        ) : (
          repositories.map((repository) => {
            const status =
              repository.status.toLowerCase();

            return (
              <article
                className="repository-card"
                key={repository.id}
              >
                <div className="repository-card-header">
                  <div>
                    <strong>{repository.name}</strong>

                    <p>{repository.url}</p>
                  </div>

                  <span
                    className={
                      `repository-status status-${status}`
                    }
                  >
                    {repository.status}
                  </span>
                </div>

                <div className="repository-meta">
                  <span>
                    Branch: {repository.default_branch}
                  </span>

                  <span>
                    Language:{" "}
                    {repository.language || "Unknown"}
                  </span>

                  <span>
                    ID: {repository.id}
                  </span>
                </div>

                {[
                  "pending",
                  "cloning",
                  "connected",
                  "analyzing",
                ].includes(status) && (
                  <p className="repository-processing">
                    {isStalled(repository)
                      ? "Indexing has been pending for over 10 minutes. You can retry it."
                      : "Indexing in progress. Status refreshes automatically."}
                  </p>
                )}

                {status === "failed" && (
                  <p className="project-error">
                    Ingestion failed. Check the repository
                    URL, branch and backend worker logs.
                  </p>
                )}

                <div className="repository-actions">
                  {(status === "failed" || isStalled(repository)) && (
                    <button
                      type="button"
                      className="subtle-button"
                      disabled={saving}
                      onClick={() => void retryRepository(repository.id)}
                    >
                      Retry indexing
                    </button>
                  )}
                  <button
                    type="button"
                    className="primary-button"
                    disabled={
                      saving || status !== "ready"
                    }
                    onClick={() => {
                      setSelectedId(repository.id);
                      onSelect?.(repository);
                    }}
                  >
                    {selectedId === repository.id
                      ? "Selected"
                      : "Open engineering workspace"}
                  </button>

                  <button
                    type="button"
                    className="subtle-button"
                    disabled={
                      saving || !repository.workspace_id
                    }
                    onClick={() =>
                      void verifyRepository(repository.id)
                    }
                  >
                    Verify workspace
                  </button>

                  <button
                    type="button"
                    className="subtle-button danger-button"
                    disabled={saving}
                    onClick={() =>
                      void deleteRepository(repository)
                    }
                  >
                    Remove
                  </button>
                </div>
              </article>
            );
          })
        )}
      </div>

      {verification && (
        <div className="repository-verification">
          <h3>Workspace verification result</h3>

          <pre>
            {JSON.stringify(verification, null, 2)}
          </pre>
        </div>
      )}
    </section>
  );
}
