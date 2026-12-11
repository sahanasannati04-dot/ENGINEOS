
"use client";

import {
  useEffect,
  useState,
  type FormEvent,
} from "react";

import engineApi, {
  getToken,
  type User,
  type Project,
  type Repository,
} from "@/lib/engine-api";

import RepositoryWorkspace from "./repository-workspace";
import AgentWorkspace from "./agent-workspace";
import ModificationWorkspace from "./modification-workspace";
import WorkflowWorkspace from "./workflow-workspace";


export default function ProjectWorkspace() {
  const [user, setUser] = useState<User | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);

  const [selectedProjectId, setSelectedProjectId] =
    useState<number | null>(null);

  const [selectedRepository, setSelectedRepository] =
    useState<Repository | null>(null);

  const [authMode, setAuthMode] =
    useState<"login" | "register">("login");

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");

  const [projectName, setProjectName] = useState("");
  const [description, setDescription] = useState("");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;

    async function restoreSession() {
      try {
        if (!getToken()) return;

        const currentUser = await engineApi.me();
        const currentProjects =
          await engineApi.listProjects();

        if (active) {
          setUser(currentUser);
          setProjects(currentProjects);
        }
      } catch (err) {
        if (active) {
          setError(
            err instanceof Error
              ? err.message
              : "Unable to restore session."
          );
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    void restoreSession();

    return () => {
      active = false;
    };
  }, []);

  async function authenticate(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    setBusy(true);
    setError("");
    setMessage("");

    try {
      if (authMode === "register") {
        await engineApi.register(
          email.trim(),
          fullName.trim(),
          password
        );

        setAuthMode("login");
      }

      await engineApi.login(email.trim(), password);

      const currentUser = await engineApi.me();
      const currentProjects =
        await engineApi.listProjects();

      setUser(currentUser);
      setProjects(currentProjects);
      setPassword("");
      setMessage("Authentication successful.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Authentication failed."
      );
    } finally {
      setBusy(false);
    }
  }

  async function createProject(
    event: FormEvent<HTMLFormElement>
  ) {
    event.preventDefault();

    if (!projectName.trim()) return;

    setBusy(true);
    setError("");
    setMessage("");

    try {
      const project = await engineApi.createProject(
        projectName.trim(),
        description.trim()
      );

      setProjects((previous) => [
        project,
        ...previous,
      ]);

      setSelectedProjectId(project.id);
      setSelectedRepository(null);

      setProjectName("");
      setDescription("");
      setMessage("Project created successfully.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Project creation failed."
      );
    } finally {
      setBusy(false);
    }
  }

  async function refreshProjects() {
    setBusy(true);
    setError("");

    try {
      setProjects(await engineApi.listProjects());
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to refresh projects."
      );
    } finally {
      setBusy(false);
    }
  }

  function logout() {
    engineApi.logout();

    setUser(null);
    setProjects([]);
    setSelectedProjectId(null);
    setSelectedRepository(null);
    setPassword("");
    setError("");
    setMessage("");
  }

  if (loading) {
    return (
      <section className="panel project-workspace">
        <p>Loading engineering workspace...</p>
      </section>
    );
  }

  const selectedProject = projects.find(
    (project) => project.id === selectedProjectId
  );

  return (
    <div className="live-workspace">
      <section className="panel project-workspace">
        <div className="panel-heading">
          <div>
            <h2>Project workspace</h2>

            <p>
              {user
                ? `Signed in as ${user.full_name}`
                : "Sign in to access your projects."}
            </p>
          </div>

          {user && (
            <button
              className="subtle-button"
              disabled={busy}
              onClick={logout}
            >
              Sign out
            </button>
          )}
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

        {!user ? (
          <form
            className="project-auth-form"
            onSubmit={authenticate}
          >
            <h3>
              {authMode === "login"
                ? "Sign in to ENGINEOS"
                : "Create your account"}
            </h3>

            {authMode === "register" && (
              <input
                required
                aria-label="Full name"
                placeholder="Full name"
                value={fullName}
                onChange={(event) =>
                  setFullName(event.target.value)
                }
              />
            )}

            <input
              type="email"
              required
              aria-label="Email address"
              autoComplete="email"
              placeholder="Email address"
              value={email}
              onChange={(event) =>
                setEmail(event.target.value)
              }
            />

            <input
              type="password"
              required
              aria-label="Password"
              autoComplete={
                authMode === "login"
                  ? "current-password"
                  : "new-password"
              }
              placeholder="Password"
              value={password}
              onChange={(event) =>
                setPassword(event.target.value)
              }
            />

            <button
              type="submit"
              className="primary-button"
              disabled={busy}
            >
              {busy
                ? "Please wait..."
                : authMode === "login"
                  ? "Sign in"
                  : "Register"}
            </button>

            <button
              type="button"
              className="subtle-button"
              disabled={busy}
              onClick={() => {
                setAuthMode(
                  authMode === "login"
                    ? "register"
                    : "login"
                );
                setError("");
              }}
            >
              {authMode === "login"
                ? "Create an account"
                : "Already registered? Sign in"}
            </button>
          </form>
        ) : (
          <>
            <div className="repository-summary">
              <article className="metric-card">
                <p className="metric-label">
                  Your projects
                </p>

                <strong>{projects.length}</strong>
              </article>

              <article className="metric-card">
                <p className="metric-label">
                  Active repository
                </p>

                <strong style={{ fontSize: 18 }}>
                  {selectedRepository?.name || "None"}
                </strong>
              </article>
            </div>

            <form
              className="project-create-form"
              onSubmit={createProject}
            >
              <h3>Create a project</h3>

              <input
                required
                maxLength={150}
                aria-label="Project name"
                placeholder="Project name"
                value={projectName}
                onChange={(event) =>
                  setProjectName(event.target.value)
                }
              />

              <textarea
                aria-label="Project description"
                placeholder="Project description"
                value={description}
                onChange={(event) =>
                  setDescription(event.target.value)
                }
              />

              <button
                type="submit"
                className="primary-button"
                disabled={busy}
              >
                Create project
              </button>
            </form>

            <div className="project-list">
              <div className="panel-heading">
                <h3>Your projects</h3>

                <button
                  className="subtle-button"
                  disabled={busy}
                  onClick={() => void refreshProjects()}
                >
                  Refresh
                </button>
              </div>

              {projects.length === 0 && (
                <p className="project-empty">
                  Create your first engineering project.
                </p>
              )}

              {projects.map((project) => (
                <article
                  className="project-item"
                  key={project.id}
                >
                  <div>
                    <strong>{project.name}</strong>

                    <p>
                      {project.description ||
                        "No description"}
                    </p>

                    <small>
                      Status: {project.status}
                    </small>
                  </div>

                  <button
                    className={
                      selectedProjectId === project.id
                        ? "primary-button"
                        : "subtle-button"
                    }
                    disabled={busy}
                    onClick={() => {
                      setSelectedProjectId(project.id);
                      setSelectedRepository(null);
                    }}
                  >
                    {selectedProjectId === project.id
                      ? "Selected"
                      : "Open project"}
                  </button>
                </article>
              ))}
            </div>
          </>
        )}
      </section>

      {user && selectedProject && (
        <RepositoryWorkspace
          key={selectedProject.id}
          projectId={selectedProject.id}
          onSelect={setSelectedRepository}
        />
      )}

      {user &&
        selectedProject &&
        selectedRepository && (
          <AgentWorkspace
            key={selectedRepository.id}
            projectId={selectedProject.id}
            repository={selectedRepository}
          />
        )}

      {user && selectedProject && selectedRepository && (
        <ModificationWorkspace
          key={`modifications-${selectedRepository.id}`}
          projectId={selectedProject.id}
          repositoryId={selectedRepository.id}
        />
      )}

      {user && selectedProject && selectedRepository && (
        <WorkflowWorkspace
          key={`workflow-${selectedRepository.id}`}
          repositoryId={selectedRepository.id}
        />
      )}
    </div>
  );
}
