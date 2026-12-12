# AI Support Ticket Assistant

An AI-powered Customer Support Ticket Management Assistant built with Python, Streamlit, Groq LLM (using native tool/function calling), and PostgreSQL.

## Objective

Provide a modular, test-ready customer support ticket management platform where users can submit and track support tickets, interact with an AI assistant powered by Groq tool calling, and view operational metrics and administrative controls through a Streamlit interface.

## Technology Stack

- **Language:** Python
- **Frontend / UI:** Streamlit
- **AI / LLM:** Groq (`groq`) with native tool/function calling (`openai/gpt-oss-120b`)
- **Database:** PostgreSQL (`sqlalchemy`, `psycopg[binary]`)
- **Configuration & Validation:** `python-dotenv`, `email-validator`, `pandas`
- **Testing:** `pytest`, `pytest-cov`, `pytest-mock`

## AI Tool-Calling Architecture

- `ai/prompts.py` defines the customer-support system prompt (`SYSTEM_PROMPT`, `build_system_prompt`) enforcing honest responses, follow-up questions for missing fields, and strict non-fabrication of ticket IDs or statuses.
- `ai/tool_schemas.py` defines Groq-compatible schemas for four customer-facing tools only: `create_ticket`, `get_ticket`, `update_ticket`, and `track_ticket_status`. Admin-only operations (`get_all_tickets`, `admin_update_ticket`) and trusted identity fields are excluded from the schemas.
- `ai/tools.py` validates model arguments, injects the verified session identity (`AuthenticatedIdentity`) from the application layer, delegates to `services/ticket_service.py`, and returns structured JSON-serializable results without exposing internal exceptions or credentials.
- `ai/llm.py` configures the `Groq` client from `config/settings.py` and runs a bounded tool-calling loop (`run_support_chat`) with `DEFAULT_MAX_TOOL_ITERATIONS = 5` to prevent infinite loops.

## Required Environment Variables

Configure these in `.env` (or `.streamlit/secrets.toml` for Streamlit deployment):

- `DATABASE_URL` — PostgreSQL (Neon) connection string (`?sslmode=require`)
- `GROQ_API_KEY` — Groq API key for LLM completions and tool calling
- `GROQ_MODEL` *(optional)* — Groq tool-calling model override (defaults to `openai/gpt-oss-120b`)
- `ADMIN_USERNAME` and `ADMIN_PASSWORD_HASH` (or `ADMIN_PASSWORD`) — administrator dashboard authentication
- `SESSION_SECRET_KEY` — HMAC signing key for customer session tokens

## Project Structure

- `customer_app.py` — Standalone customer support portal (AI Chat, Create Ticket, Track My Tickets)
- `admin_app.py` — Standalone administrator portal (metrics, ticket search/filter, status & priority management)
- `app.py` — Combined local development launcher
- `config/` — Application configuration and settings
- `database/` — Database connection, ORM models, and initialization
- `services/` — Business logic for tickets and authentication
- `ai/` — Groq LLM integration, prompts, tool schemas, and tool execution
- `ui/` — Streamlit UI modules (chatbot, ticket form, dashboard, admin)
- `utils/` — Input validators and shared constants
- `tests/` — Unit and workflow test suite
- `.streamlit/` — Streamlit deployment secret templates
- `.github/workflows/` — CI test automation workflow

## Running Locally

```powershell
# Customer portal (port 8501)
streamlit run customer_app.py

# Admin portal (port 8502)
streamlit run admin_app.py --server.port 8502
```
