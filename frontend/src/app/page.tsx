
"use client";

import { useEffect, useState } from "react";
import ProjectWorkspace from "./project-workspace";
import engineApi from "@/lib/engine-api";

export default function Home() {
  const [backendStatus, setBackendStatus] = useState(
    "Checking connection..."
  );

  useEffect(() => {
    let active = true;
    let checking = false;
    let connected = false;
    const started = Date.now();

    async function checkHealth() {
      if (!active || checking || document.hidden) return;

      checking = true;

      try {
        const result = await engineApi.health();

        if (active) {
          connected = true;
          setBackendStatus(
            result.status === "healthy"
              ? "Connected"
              : "Backend requires attention"
          );
        }
      } catch {
        if (active) {
          setBackendStatus(!connected && Date.now() - started < 60000
            ? "Starting backend…" : "Backend offline");
        }
      } finally {
        checking = false;
      }
    }

    void checkHealth();

    const timer = window.setInterval(checkHealth, 15000);

    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#overview">
          <span className="brand-mark">
            <span />
            <span />
            <span />
            <span />
          </span>

          <span className="brand-copy">
            <strong>
              ENGINE<span>OS</span>
            </strong>
            <small>AI ENGINEERING PLATFORM</small>
          </span>
        </a>

        <nav className="sidebar-nav">
          <div className="nav-group">
            <p className="nav-heading">WORKSPACE</p>

            <a className="nav-item" href="#overview">
              Overview
            </a>

            <a className="nav-item" href="#projects">
              Projects and repositories
            </a>
          </div>
        </nav>

        <div className="sidebar-bottom">
          <div className="usage-card">
            <strong>Backend connection</strong>

            <p
              role="status"
              style={{
                marginTop: 12,
                color:
                  backendStatus === "Connected"
                    ? "var(--green)"
                    : "var(--muted)",
              }}
            >
              {backendStatus}
            </p>

            <small>Live FastAPI health monitoring</small>
          </div>
        </div>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <div className="breadcrumbs">
            <span>ENGINEOS</span>
            <span>/</span>
            <strong>Engineering workspace</strong>
          </div>

          <span role="status">{backendStatus}</span>
        </header>

        <div className="dashboard-content">
          <section id="overview" className="page-heading">
            <div>
              <div className="eyebrow">
                <span className="eyebrow-line" />
                AI SOFTWARE ENGINEERING
              </div>

              <h1>Engineering workspace</h1>

              <p>
                Understand, investigate, modify and validate
                software repositories.
              </p>
            </div>
          </section>

          <section className="hero-panel">
            <div className="hero-grid" />

            <div className="hero-content">
              <span className="hero-kicker">
                YOUR AI ENGINEERING COPILOT
              </span>

              <h2>
                From codebase to <span>clarity.</span>
              </h2>

              <p>
                Connect your repositories, investigate bugs,
                review proposed changes and execute
                controlled engineering workflows.
              </p>

              <div className="hero-actions">
                <a className="hero-button" href="#projects">
                  Open workspace
                </a>
              </div>
            </div>

            <div className="hero-footer">
              <span>Repository intelligence</span>
              <span>Human-approved changes</span>
              <span>Validation-first engineering</span>
            </div>
          </section>

          <div id="projects">
            <ProjectWorkspace />
          </div>

          <footer className="app-footer">
            <span>ENGINEOS</span>
            <span>
              AI Software Engineering Agent Platform
            </span>
            <span>{process.env.NODE_ENV === "development" ? "Local development" : "Cloud deployment"}</span>
          </footer>
        </div>
      </main>
    </div>
  );
}
