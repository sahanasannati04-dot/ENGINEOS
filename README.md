# ENGINEOS

Explore a Python repository, ask questions about its code, and review proposed changes before they reach the workspace.

[Open the live workspace](https://engineos.vercel.app/) · [API health](https://engineos-3ftn.onrender.com/api/v1/health) · [Source](https://github.com/sahanasannati04-dot/ENGINEOS) · [CI runs](https://github.com/sahanasannati04-dot/ENGINEOS/actions/workflows/ci.yml)

## Review a change

1. Sign in, open a project, and select a repository you own. Index its source so the agent can retrieve relevant code.
2. Ask the agent to explain a function or investigate a bug. When it prepares a change, open **Modification Review** and compare the original code, proposal, and diff.
3. Choose **Reject proposal** and confirm to keep the original files unchanged. The proposal remains in history as rejected. Cancel the prompt to leave it pending.
4. To apply a change instead, confirm that you reviewed it and choose **Approve and validate**. Inspect the validation result before continuing. Eligible applied changes can be rolled back.

Only the owner can reject a prepared proposal awaiting approval. Concurrent approval and rejection requests compete for one decision. Rejecting a corrective proposal leaves the failed change for manual review.

## Architecture

| Component | Responsibility |
|---|---|
| Next.js and TypeScript on Vercel | Project dashboard, repository chat, diff review, workflow progress, and reports |
| FastAPI on Render | Authentication, ownership checks, proposal state transitions, and validation coordination |
| PostgreSQL and pgvector | Project and conversation history, code embeddings, and modification records |
| Redis and ARQ | Background jobs for repository processing |
| Python AST analysis and Gemini | Symbol discovery, context retrieval, explanations, and proposed edits |
| Validation | Local Docker sandbox and a [cloud Python validation pilot](backend/VERCEL_SANDBOX_PILOT.md) with a narrower scope |

## Verification

The [Reject proposal release](https://github.com/sahanasannati04-dot/ENGINEOS/pull/4) covered **894 backend cases**. Windows passed 892 and skipped two symlink cases. Both passed separately on Linux. Coverage includes cross-user access, conflicting decisions, recovery, and file preservation.

[Release CI](https://github.com/sahanasannati04-dot/ENGINEOS/actions/runs/52525488761) passed migrations, regression tests, dependency audits, lint, type checks, and the production build. A local Chrome test verified cancellation and persisted rejection against an isolated PostgreSQL database.

The deployed UI was checked with synthetic browser responses. The live API passed health and CORS checks and returned HTTP 401 for an unauthenticated rejection. Authenticated production rejection remains unverified because the API lacks complete test-account and project cleanup.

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

For Docker Compose, create `.env.infrastructure` with matching `POSTGRES_PASSWORD` and `REDIS_PASSWORD` values, then run:

```cmd
docker compose --env-file .env.infrastructure up -d
```

The default Compose host ports are PostgreSQL `55432` and Redis `56379`. Use these ports in `DATABASE_URL` and `REDIS_PORT` in `backend/.env`. Keep both environment files private.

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

## Running checks

Follow the [CI setup](.github/workflows/ci.yml) to create a disposable PostgreSQL instance with pgvector enabled and a separate database named `ai_engineering_platform_test`. Set `TEST_DATABASE_URL` explicitly. The test suite drops tables during cleanup. Use isolated databases for both application and test URLs.

From the backend directory, run `python -m pytest tests -q`. From the frontend directory, run the following after installing dependencies.

```bash
npm audit --audit-level=low
npm run lint
npx --no-install next typegen
npx --no-install tsc --noEmit
npm run build
```

## Limitations

Code analysis focuses on Python. Model availability affects AI features. Large-scale performance testing, crash recovery guarantees, and an independent production security assessment remain open.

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

## Developer

**Sahana Sannati**

B.Tech — Computer Science and Design

[GitHub Profile](https://github.com/sahanasannati04-dot)

## License

No open-source license has been specified.
