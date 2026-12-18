# ENGINEOS — AI Software Engineering Agent Platform

An AI-powered full-stack engineering platform for repository intelligence, intelligent code analysis, controlled code modification, automated validation, and engineering workflow automation.

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=flat-square&logo=fastapi)
![Next.js](https://img.shields.io/badge/Next.js-Frontend-black?style=flat-square&logo=nextdotjs)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-4169E1?style=flat-square&logo=postgresql)
![Gemini](https://img.shields.io/badge/Google-Gemini-8E75B2?style=flat-square)
![Docker](https://img.shields.io/badge/Docker-Sandbox-2496ED?style=flat-square&logo=docker)
![Tests](https://img.shields.io/badge/Tests-794_Passed-success?style=flat-square)

![CI](https://github.com/sahanasannati04-dot/ENGINEOS/actions/workflows/ci.yml/badge.svg)

## Overview

ENGINEOS integrates retrieval-augmented generation (RAG), semantic code search, AI agent orchestration, human-approved code modifications, and isolated test execution within a unified developer workspace.

The platform supports the software engineering lifecycle, from repository understanding and bug investigation to implementation, validation, corrective recovery, and engineering reporting.

## Key Features

- **Repository Intelligence:** Git ingestion, AST-based code analysis, semantic embeddings, hybrid retrieval, and persistent indexing recovery.
- **AI Engineering Agent:** Context-aware code explanations, bug analysis, symbol inspection, intelligent tool orchestration, and conversation history.
- **Controlled Code Modification:** Code generation, unified diff previews, explicit human approval, modification history, and rollback.
- **Automated Validation:** Docker-based test execution, resource restrictions, execution timeouts, and corrective recovery proposals.
- **Intelligent Workflows:** AI-generated engineering plans, task execution, approval management, security scanning, and structured reporting.
- **Index Synchronization:** Automatic repository reindexing after approved modifications and rollbacks.
- **Developer Workspace:** Authentication, project management, repository management, and dedicated engineering interfaces.
- **AI Reliability:** Model fallback, bounded retries, and persistent embedding checkpoints.

## Application Screenshots

### 1. Authentication

Authentication interface for accessing the ENGINEOS developer workspace.

![Authentication](screenshots/01-login.png)

### 2. Developer Dashboard

Centralized workspace for managing engineering projects and connected repositories.

![Developer Dashboard](screenshots/02-dashboard.png)

### 3. Repository Intelligence

Repository management, source code indexing, and intelligent repository analysis.

![Repository Intelligence](screenshots/03-repository.png)

### 4. AI Engineering Agent

Context-aware AI assistance for code understanding, analysis, and engineering tasks.

![AI Engineering Agent](screenshots/04-ai-agent.png)

### 5. Controlled Code Modification

Code modification proposals with unified diff previews, human approval, modification history, and rollback capabilities.

![Controlled Code Modification](screenshots/05-code-modification.png)

### 6. Automated Validation

Isolated Docker-based test execution with structured validation results and execution status.

![Automated Validation](screenshots/06-validation.png)

### 7. Engineering Workflow Automation

Structured engineering plans, task execution, progress tracking, and approval management.

![Engineering Workflow](screenshots/07-workflow.png)

### 8. Engineering Report

Consolidated engineering workflow results, recorded validation evidence, security findings, and downloadable reports.

![Engineering Report](screenshots/08-engineering-report.png)

## System Architecture

```mermaid
flowchart TD
    A[Developer] --> B[Next.js Frontend]
    B --> C[FastAPI Backend]
    C --> D[AI Engineering Agent]
    C --> E[Repository Intelligence]
    C --> F[Engineering Workflows]
    E --> G[Redis and ARQ]
    E --> H[(PostgreSQL and pgvector)]
    D --> I[Google Gemini]
    D --> J[Engineering Tools]
    F --> J
    J --> K[Code Modification]
    K --> L[Human Approval]
    L --> M[Apply and Reindex]
    M --> N[Docker Validation]
    N --> O{Tests Passed?}
    O -->|Yes| P[Engineering Report]
    O -->|No| Q[Corrective Recovery]
    Q --> L
```

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | Next.js, React, TypeScript, Tailwind CSS |
| Backend | Python, FastAPI |
| Artificial Intelligence | Google Gemini, RAG, AI Tool Orchestration |
| Code Intelligence | Python AST, Semantic Embeddings |
| Database | PostgreSQL, pgvector, SQLAlchemy |
| Background Processing | Redis, ARQ |
| Authentication | JWT, Argon2 |
| Database Migrations | Alembic |
| Testing | pytest |
| Infrastructure & CI | Docker, Docker Compose, GitHub Actions |

## Repository Structure

```text
ENGINEOS/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── db/
│   │   ├── models/
│   │   ├── schemas/
│   │   └── services/
│   ├── alembic/
│   ├── tests/
│   └── Dockerfile.sandbox
├── frontend/
│   └── src/
├── infrastructure/
├── screenshots/
│   ├── 01-login.png
│   ├── 02-dashboard.png
│   ├── 03-repository.png
│   ├── 04-ai-agent.png
│   ├── 05-code-modification.png
│   ├── 06-validation.png
│   ├── 07-workflow.png
│   └── 08-engineering-report.png
├── .github/workflows/
├── .env.example
├── compose.yaml
├── requirements.txt
└── README.md
```

## Getting Started

### Prerequisites

Python 3.13, Node.js 24, Git, PostgreSQL with pgvector, Redis, Docker, and a Google Gemini API key.

### 1. Clone the Repository

```bash
git clone https://github.com/sahanasannati04-dot/ENGINEOS.git
cd ENGINEOS
```

### 2. Configure the Backend

Using Windows Command Prompt:

```cmd
python -m venv backend\.venv
call backend\.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
copy .env.example backend\.env
```

Configure the database credentials, JWT secret, Gemini API key, Redis settings, and CORS origins in `backend/.env`.

Start PostgreSQL and Redis using local installations or the provided Docker Compose infrastructure. Ensure pgvector is enabled.

For Docker Compose, configure `.env.infrastructure` with PostgreSQL and Redis passwords, then run:

```cmd
docker compose --env-file .env.infrastructure up -d
```

The default Compose host ports are PostgreSQL `55432` and Redis `56379`. Update the backend configuration accordingly.

### 3. Build the Sandbox

From the project root:

```cmd
docker build -f backend/Dockerfile.sandbox -t engineos-sandbox:1.0 .
```

### 4. Start the Backend

```cmd
cd backend
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

### 5. Start the Background Worker

In a separate backend terminal:

```cmd
call .venv\Scripts\activate.bat
python -m arq app.services.queue.worker.WorkerSettings --verbose
```

### 6. Start the Frontend

In a separate terminal from the project root:

```cmd
cd frontend
npm ci --ignore-scripts
npm run dev
```

| Service | URL |
|---|---|
| Developer Workspace | http://localhost:3000 |
| API Documentation | http://127.0.0.1:8000/docs |
| Health Endpoint | http://127.0.0.1:8000/api/v1/health |

## Engineering Workflow

**Connect Repository → Index Code → Retrieve Context → Analyze → Propose Changes → Approve → Validate → Recover or Report**

All repository modifications require explicit human approval before execution.

## Testing & Quality Assurance

Latest local verification: December 11, 2026.

| Verification | Result |
|---|---|
| Backend Regression Tests | 794 Passed |
| Frontend ESLint | Passed |
| TypeScript Verification | Passed |
| Production Build | Passed |
| Dependency Integrity | Passed |
| Dependency Vulnerability Audits | No Known Vulnerabilities Reported |
| Database Migrations | Verified |
| Docker Sandbox Execution | Verified |
| Corrective Recovery | Verified |
| Automatic Reindexing and Rollback | Verified |
| Engineering Workflow | 7/7 Tasks Completed |

Run backend tests from the backend directory:

```bash
python -m pytest tests -q
```

Database integration tests require a dedicated test database.

GitHub Actions is configured for automated testing, dependency audits, migration checks, and frontend build verification.

## Security

- JWT authentication and Argon2 password hashing.
- Repository ownership validation and login rate limiting.
- Restricted repository URLs and workspace path validation.
- Explicit human approval for code modifications.
- Non-root, network-disabled Docker sandbox execution.
- Read-only repository mounts and resource limits.
- Repository security scanning and dependency audits.

Sensitive credentials must remain outside version control.

## Project Status

Core functionality, end-to-end engineering workflows, and hosted GitHub Actions CI have been successfully verified.

- Backend regression tests: 794 passed
- Backend and frontend CI: Passed
- Engineering workflow: 7/7 tasks completed
- Cloud deployment: Pending

Repository intelligence primarily supports Python source code. AI operations depend on external model availability. Full crash-atomic recovery, large-scale performance testing, and independent production security assessment remain pending.

## Developer

**Sahana Sannati**

B.Tech — Computer Science and Design

[GitHub Profile](https://github.com/sahanasannati04-dot)

## License

No open-source license has been specified.

---

**ENGINEOS — Repository Intelligence. AI Engineering. Controlled Execution.**