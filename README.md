# Codenixia AI-Powered Business Automation Assistant

An end-to-end **AI-Powered Business Automation Assistant** built for the **Codenixia Round-1 Practical Assessment (AI / LLM / Automation Internship Program)**.

It combines a knowledge-grounded AI chatbot, lead capture system, SQLite persistence, an automated AI lead-qualification & notification workflow, and a passcode-protected Admin Dashboard in a single deployable FastAPI application.

---

## System Architecture

```mermaid
flowchart LR
    User["User Browser (/)"] -->|Chat & Lead Form| FastAPI["FastAPI Backend"]
    Admin["Admin Browser (/admin)"] -->|Dashboard & CSV Export| FastAPI

    FastAPI -->|Retrieve Snippets| KB["Knowledge Base (JSON)"]
    FastAPI -->|Generate Reply & Score| LLM["LLM Service (Gemini / OpenAI / Fallback)"]
    FastAPI -->|Read / Write| DB[("SQLite Database")]
    FastAPI -->|Background Task| Auto["Automation Engine"]

    Auto -->|1. AI Qualification + Email Draft| LLM
    Auto -->|2. SMTP Email / Webhook Alert| Notif["Notification Channels"]
    Auto -->|3. Audit Trail| DB
```

---

## Mandatory Modules Coverage

| Module | Implementation | Key Files |
| :--- | :--- | :--- |
| **AI Assistant / Chatbot** | Context-aware chatbot grounded in Codenixia's knowledge base with conversation history & intent detection | [llm_service.py](app/services/llm_service.py), [knowledge_service.py](app/services/knowledge_service.py) |
| **Lead Capture System** | Interactive inquiry form + in-chat intent banner prompting users to submit details | [index.html](app/templates/index.html), [api.py](app/routes/api.py) |
| **Data Storage** | SQLite database storing `leads`, `chat_messages`, and `automation_logs` + CSV export | [database.py](app/db/database.py) |
| **Automation Workflow** | Async pipeline: Lead Submitted → AI Scoring (`Hot`/`Warm`/`Cold`) & Email Draft → SMTP/Webhook Notification → Audit Log | [automation_service.py](app/services/automation_service.py) |
| **Dashboard / Admin View** | Passcode-gated `/admin` UI with KPI cards, lead status management, automation logs, chat history, and CSV export | [admin.html](app/templates/admin.html) |
| **Deployment** | GitHub-ready repository + Render Blueprint (`render.yaml`) & `Dockerfile` | [render.yaml](render.yaml), [Dockerfile](Dockerfile) |

---

## Tech Stack

- **Backend**: Python 3.11+, FastAPI, Uvicorn, Pydantic v2
- **AI / LLM**: Google Gemini (`google-genai`), OpenAI (`openai`), plus deterministic KB fallback
- **Knowledge Retrieval**: Structured JSON catalog with keyword relevance scoring
- **Database**: SQLite3 (`data/assistant.db`)
- **Frontend**: Jinja2 Templates, Tailwind CSS, Vanilla JavaScript
- **Testing**: Pytest + FastAPI `TestClient`
- **Deployment**: GitHub + Render / Docker

---

## Local Setup

### 1. Clone the repository
```bash
git clone <your-github-repo-url>
cd codenixia-assessment
```

### 2. Configure environment variables
```bash
cp .env.example .env
```
Edit `.env` and add your `GEMINI_API_KEY` (or `OPENAI_API_KEY`). If no API key is provided, the app automatically runs in `fallback` mode using the local knowledge base so all features remain testable.

### 3. Install dependencies & run
Using **uv** (recommended):
```bash
uv sync
uv run uvicorn app.main:app --reload
```

Or using **pip**:
```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open:
- **User Portal (Chatbot + Lead Form)**: `http://localhost:8000`
- **Admin Dashboard**: `http://localhost:8000/admin` (default passcode: `codenixia-admin`)

---

## Configuration Reference (`.env`)

| Variable | Description | Default |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | Primary provider: `gemini`, `groq`, `openai`, or `fallback` | `gemini` |
| `GEMINI_API_KEY` | Google Gemini API key | *(empty)* |
| `GEMINI_MODEL` | Gemini model name | `gemini-2.5-flash` |
| `GROQ_API_KEY` | Groq API key (optional) | *(empty)* |
| `GROQ_MODEL` | Groq model name | `openai/gpt-oss-120b` |
| `OPENAI_API_KEY` | OpenAI API key (optional) | *(empty)* |
| `ADMIN_PASSCODE` | Passcode for `/admin` and `/api/admin/*` | `codenixia-admin` |
| `DATABASE_PATH` | SQLite file path | `data/assistant.db` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `NOTIFICATION_EMAIL` | Optional SMTP credentials for live email alerts | *(empty)* |
| `WEBHOOK_URL` | Optional Discord/Slack/n8n webhook URL for lead alerts | *(empty)* |

---

## Running Automated Tests

```bash
uv run pytest -v
```

---

## Deploying to Render (Live Hosted Link)

1. Push this repository to **GitHub**.
2. In the [Render Dashboard](https://dashboard.render.com/), click **New + → Blueprint** (or **Web Service**) and connect your GitHub repo.
3. Render will automatically detect `render.yaml` (`pip install -r requirements.txt` and `uvicorn app.main:app --host 0.0.0.0 --port $PORT`).
4. Add your `GEMINI_API_KEY` (and optional `WEBHOOK_URL` / SMTP vars) in Render's **Environment** tab.
5. Verify the live URL using `/health`, `/`, and `/admin`.
