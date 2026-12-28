
# Rootly AI Production Agent

![Rootly AI Agent - Incident Resolution Banner](./assets/Rootly%20AI%20Incident%20Resolution%20Dashboard.png)

**Detect. Investigate. Resolve. Verify.**

Rootly AI Production Agent is an AI-powered incident investigation and recovery platform designed to help developers investigate production failures, generate safe code-patch proposals, validate proposed fixes in isolated Docker environments, and review recovery outcomes before applying changes.

It combines LLM-powered investigation, retrieval-augmented memory, automated testing, human approval workflows, and observability in one platform.

## Key Features

- **AI incident investigation:** Analyze incidents using logs, repository code, and contextual evidence.
- **Multiple LLM providers:** Gemini as the primary provider, Groq as fallback, and an offline stub provider.
- **Hybrid RAG memory:** Semantic retrieval using Sentence Transformers and pgvector, combined with PostgreSQL full-text search.
- **Patch proposal generation:** Generate proposed code changes based on incident findings.
- **Human-in-the-loop approval:** Explicitly approve or reject proposed patches before staging.
- **Isolated patch staging:** Prepare approved proposals in a separate workspace without automatically modifying the original repository.
- **Docker-based verification:** Run tests in disposable containers with network access disabled.
- **Webhook integration:** Accept incident events with authentication and duplicate-event protection.
- **Recovery reports:** Provide a report describing the recovery and verification status.
- **Failure simulation:** Reproduce selected failure scenarios and demonstrate recovery workflows.
- **OpenTelemetry monitoring:** Instrument FastAPI and HTTPX and export traces through OTLP.
- **Operations dashboard:** React and TypeScript frontend connected to the FastAPI backend.

## Frontend Dashboard Preview

![Rootly AI Command Center Dashboard](./assets/Rootly%20AI%20Command%20Center%20Dashboard.png)

## Architecture

```text
                 Incident Sources
                        |
                        v
                 FastAPI Backend
                        |
                        v
               Incident Orchestrator
                        |
             +----------+----------+
             |                     |
             v                     v
       LLM Providers          Evidence Tools
       Gemini / Groq          Logs / Code
       Offline Stub                |
             |                     |
             +----------+----------+
                        |
                        v
                 Hybrid RAG Memory
             PostgreSQL / pgvector
              Semantic + FTS Search
                        |
                        v
                Patch Proposal
                        |
                        v
                 Human Approval
                        |
                        v
                 Patch Staging
                        |
                        v
               Docker Verification
                        |
                        v
                 Recovery Report

             React Operations Dashboard
                        |
                        v
                 FastAPI REST API

              OpenTelemetry / Jaeger
```

## Technology Stack

### Backend
- Python 3.11
- FastAPI
- Pydantic v2
- HTTPX
- Pytest

### AI and Retrieval
- Google Gemini
- Groq
- Sentence Transformers
- PostgreSQL
- pgvector
- PostgreSQL Full-Text Search

### Verification and Monitoring
- Docker
- OpenTelemetry
- OTLP
- Jaeger

### Frontend
- React
- TypeScript
- Vite
- Tailwind CSS
- Lucide React

## Project Structure

```text
rootly-ai-production-agent/
|
|-- app/
|   |-- agent/
|   |   |-- orchestrator.py
|   |   |-- patch_service.py
|   |   `-- state_machine.py
|   |
|   |-- api/
|   |   |-- failure_simulations.py
|   |   |-- patch_staging.py
|   |   |-- patch_verification.py
|   |   |-- recovery_reports.py
|   |   |-- schemas.py
|   |   `-- webhooks.py
|   |
|   |-- llm/
|   |   |-- gemini.py
|   |   |-- groq.py
|   |   |-- patch_provider.py
|   |   |-- provider.py
|   |   `-- stub.py
|   |
|   |-- memory/
|   |   |-- database.py
|   |   |-- embeddings.py
|   |   |-- retriever.py
|   |   `-- store.py
|   |
|   |-- monitoring/
|   |   `-- telemetry.py
|   |
|   |-- security/
|   |   |-- approval.py
|   |   |-- permissions.py
|   |   `-- redaction.py
|   |
|   `-- tools/
|       |-- code_analyzer.py
|       |-- failure_simulator.py
|       |-- log_analyzer.py
|       |-- patch_generator.py
|       |-- patch_workspace.py
|       |-- test_runner.py
|       `-- verification_runner.py
|
|-- demo_order_service/
|-- frontend/
|-- simulator/
|-- tests/
|-- Dockerfile.verification
|-- requirements-verification.txt
|-- requirements.txt
|-- main.py
`-- README.md
```

## Prerequisites

Install the following before running the project:

- Python 3.11
- Node.js and npm
- Docker Desktop with the Linux container engine
- Git
- PostgreSQL database with pgvector support for persistent retrieval memory
- Gemini and/or Groq API credentials for hosted LLM inference

## Installation

Clone the repository:

```bash
git clone https://github.com/AmithValluri07/rootly-ai-production-agent.git
cd rootly-ai-production-agent
```

Create and activate a virtual environment.

**Windows CMD:**

```cmd
python -m venv .venv
.venv\Scripts\activate
```

Install Python dependencies:

```cmd
python -m pip install -r requirements.txt
```

Check installed dependencies:

```cmd
python -m pip check
```

## Environment Configuration

Create a `.env` file in the project root.

Configure the variables required for the integrations you intend to use:

```env
# LLM providers
GEMINI_API_KEY=your_gemini_api_key
GROQ_API_KEY=your_groq_api_key

# Optional model overrides
GEMINI_MODEL=your_gemini_model
GROQ_MODEL=your_groq_model

# Repository to investigate
ROOTLY_REPOSITORY_PATH=path_to_your_repository

# PostgreSQL connection
DATABASE_URL=your_postgresql_connection_string

# Webhook authentication
ROOTLY_WEBHOOK_SECRET=your_webhook_secret

# OpenTelemetry
OTEL_SERVICE_NAME=rootly-ai-production-agent
ROOTLY_ENVIRONMENT=local
OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://localhost:4318/v1/traces
ROOTLY_OTEL_CONSOLE=false
```

Replace placeholders with your own values. Do not commit `.env`, API keys, database credentials, or webhook secrets to GitHub.

## Running the Backend

From the project root:

```cmd
.venv\Scripts\activate
python -m uvicorn main:app --reload
```

Backend URL:

```text
http://127.0.0.1:8000
```

Interactive API documentation:

```text
http://127.0.0.1:8000/docs
```

OpenAPI schema:

```text
http://127.0.0.1:8000/openapi.json
```

## Running the Frontend Dashboard

Open another terminal:

```cmd
cd frontend
npm install
npm run dev
```

Open:

```text
http://localhost:5173
```

Build the frontend for production:

```cmd
npm run build
```

## Docker Patch Verification

Make sure Docker Desktop is running.

Build the verification image from the project root:

```cmd
docker build -f Dockerfile.verification -t rootly-verification:latest .
```

The verification runner uses a disposable container to execute the configured test suite.

The verification workflow is designed to:

- Use an isolated workspace.
- Disable container network access during verification.
- Avoid modifying the original repository.
- Apply a fixed test command.
- Enforce execution timeouts.
- Clean up temporary containers.

Patch approval, staging, verification, and manual application remain separate steps. Verification does not automatically apply a patch to the original repository.

## OpenTelemetry and Jaeger

Rootly supports OpenTelemetry instrumentation for FastAPI and HTTPX.

Start a local Jaeger instance:

```cmd
docker run -d --name rootly-jaeger -e COLLECTOR_OTLP_ENABLED=true -p 16686:16686 -p 4317:4317 -p 4318:4318 jaegertracing/all-in-one:latest
```

Configure the OTLP HTTP endpoint:

```cmd
set OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://localhost:4318/v1/traces
```

Optionally enable console trace output:

```cmd
set ROOTLY_OTEL_CONSOLE=true
```

Start the backend:

```cmd
python -m uvicorn main:app --reload
```

Jaeger UI:

```text
http://localhost:16686
```

Select the `rootly-ai-production-agent` service and use **Find Traces** to inspect exported application traces.

## API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | Application health |
| GET | `/incidents` | List incidents |
| POST | `/incidents` | Create an incident |
| GET | `/incidents/{incident_id}` | Incident details |
| POST | `/incidents/{incident_id}/patch-proposals` | Generate patch proposal |
| GET | `/incidents/{incident_id}/patch-proposals` | List proposals |
| GET | `/incidents/{incident_id}/patch-proposals/{proposal_id}` | Proposal details |
| POST | `/incidents/{incident_id}/patch-proposals/{proposal_id}/approve` | Approve proposal |
| POST | `/incidents/{incident_id}/patch-proposals/{proposal_id}/reject` | Reject proposal |
| POST | `/incidents/{incident_id}/patch-proposals/{proposal_id}/stage` | Stage approved proposal |
| POST | `/incidents/{incident_id}/patch-proposals/{proposal_id}/verify` | Verify staged proposal |
| GET | `/incidents/{incident_id}/patch-proposals/{proposal_id}/report` | Recovery report |
| POST | `/webhooks/incidents` | Incident webhook intake |
| GET | `/failure-simulations` | List failure scenarios |
| POST | `/failure-simulations/{scenario_id}/run` | Run failure simulation |
| POST | `/order-demo/recovery/run` | Run order recovery demo |
| POST | `/recovery-orchestrations/{scenario_id}/run` | Run recovery orchestration |

See `/docs` for request schemas and interactive endpoint testing.

## Testing

Run the complete backend test suite:

```cmd
python -m pytest -q
```

Run a specific test module:

```cmd
python -m pytest -q tests/test_telemetry.py
```

Check dependency consistency:

```cmd
python -m pip check
```

Build the frontend:

```cmd
cd frontend
npm run build
```

## Safety and Design Principles

Rootly follows several important safety principles:

1. **Human approval:** Generated patch proposals require explicit review and approval.
2. **Isolation:** Patch staging and verification use separate workspaces and disposable containers.
3. **No automatic production changes:** Successful verification does not mean a patch is automatically applied.
4. **Webhook protection:** Webhook intake supports authentication and duplicate-event handling.
5. **Secret protection:** Credentials should be supplied through environment configuration rather than source code.
6. **Traceability:** Application instrumentation provides visibility into backend request execution.

## Project Goals

This project demonstrates practical engineering concepts across:

- Agentic AI and LLM integration
- Retrieval-augmented generation
- Backend API development
- Incident investigation and recovery workflows
- Safe code-patch automation
- Docker-based test isolation
- Human-in-the-loop system design
- Observability and distributed tracing
- Full-stack application development

## Author

**Amith Valluri**

- GitHub: [AmithValluri07](https://github.com/AmithValluri07)
- LinkedIn: [Amith Valluri](https://www.linkedin.com/in/amith-valluri-280b99288)

---

*Rootly AI Production Agent — Detect. Investigate. Resolve. Verify.*
