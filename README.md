# AI Support Ticket Assistant

An AI-powered Customer Support Ticket Management Assistant built with Python, Streamlit, Groq LLM (using native tool/function calling), and PostgreSQL.

## Objective

Provide a modular, test-ready customer support ticket management platform where users can submit and track support tickets, interact with an AI assistant powered by Groq tool calling, and view operational metrics and administrative controls through a Streamlit interface.

## Technology Stack

- **Language:** Python
- **Frontend / UI:** Streamlit
- **AI / LLM:** Groq (`groq`) with native tool/function calling
- **Database:** PostgreSQL (`sqlalchemy`, `psycopg[binary]`)
- **Configuration & Validation:** `python-dotenv`, `email-validator`, `pandas`
- **Testing:** `pytest`, `pytest-cov`, `pytest-mock`

## Project Structure

- `app.py` — Streamlit application entry point
- `config/` — Application configuration and settings
- `database/` — Database connection, ORM models, and initialization
- `services/` — Business logic for tickets and authentication
- `ai/` — Groq LLM integration, prompts, and tool definitions
- `ui/` — Streamlit UI modules (chatbot, ticket form, dashboard, admin)
- `utils/` — Input validators and shared constants
- `tests/` — Unit and workflow test suite
- `.streamlit/` — Streamlit deployment secret templates
- `.github/workflows/` — CI test automation workflow
