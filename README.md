# AI Support Ticket Management Assistant

An AI-powered customer support ticket management platform built with Python, Streamlit, Groq LLM, and PostgreSQL. The application uses native LLM tool calling to perform ticket operations and provides separate portals for customers and administrators.

## Live Applications

| Application | Link |
|---|---|
| Customer Portal | [Open Customer Portal](https://ai-support-ticket-customer.streamlit.app/) |
| Admin Portal | [Open Admin Portal](https://ai-support-ticket-manager.streamlit.app/) |

**Source Code:** [GitHub Repository](https://github.com/udhaya-dvs45/ai-support-ticket-assistant)

## Overview

The AI Support Ticket Management Assistant simplifies customer support operations through an AI-powered chatbot and a dedicated ticket management system.

Customers can interact with the AI assistant to create, retrieve, update, and track support tickets. Administrators can access a separate dashboard to monitor tickets, manage priorities, update statuses, and view support statistics.

Both applications share a centralized PostgreSQL database, ensuring that ticket information remains synchronized across the customer and administrator portals.

## Key Features

### Customer Portal

- **AI Support Chatbot:** Interact with an AI assistant powered by Groq.
- **AI-Based Ticket Creation:** Create support tickets through natural-language conversations.
- **Ticket Retrieval:** Retrieve existing tickets using ticket information.
- **Ticket Updates:** Update permitted ticket details such as subject, category, and description.
- **Ticket Tracking:** View ticket status and follow support progress.
- **Manual Ticket Creation:** Submit tickets through a dedicated form.
- **Customer Ticket Dashboard:** View and manage tickets associated with the current customer session.

### Admin Portal

- **Admin Authentication:** Restricted access using configured administrator credentials.
- **Ticket Management:** View and retrieve customer support tickets.
- **Dashboard Statistics:** Monitor ticket counts and operational metrics.
- **Search and Filtering:** Find tickets using available filters.
- **Status Management:** Update ticket statuses.
- **Priority Management:** Change ticket priorities.
- **Centralized Data:** Access tickets submitted through the customer portal.

### AI Capabilities

- Native Groq LLM tool/function calling.
- Structured tool schemas for customer ticket operations.
- Follow-up questions when required information is missing.
- Input validation before executing ticket operations.
- Database-backed responses instead of fabricated ticket records or statuses.
- Bounded tool execution to prevent uncontrolled tool-calling loops.

## Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Frontend | Streamlit |
| LLM Provider | Groq |
| AI Model | `openai/gpt-oss-120b` |
| AI Integration | Native Tool / Function Calling |
| Database | PostgreSQL |
| Database Hosting | Neon |
| ORM | SQLAlchemy |
| PostgreSQL Driver | `psycopg` |
| Configuration | `python-dotenv` |
| Data Handling | Pandas |
| Input Validation | `email-validator` |
| Testing | `pytest`, `pytest-cov`, `pytest-mock` |
| Deployment | Streamlit Community Cloud |
| Version Control | Git and GitHub |

## System Architecture

The application follows a modular architecture that separates the user interface, AI integration, business logic, authentication, and database operations.

```text
CUSTOMER PORTAL (customer_app.py)
        |
        +-------------------+-------------------+
        |                                       |
   AI Chatbot                              Ticket Form
        |                                       |
        +-------------------+-------------------+
                            |
             Groq LLM Native Tool Calling
                            |
                      AI Tool Layer
                            |
                     Ticket Services
                            |
                     Neon PostgreSQL
                    (Ticket Database)
                            |
                     Ticket Services
                            |
                     Admin Dashboard
                            |
              ADMIN PORTAL (admin_app.py)
```

## Application Modules

### 1. Presentation Layer — `ui/`

Contains the Streamlit interface components:
- `chatbot.py` — AI chatbot interface.
- `ticket_form.py` — Manual ticket creation.
- `dashboard.py` — Customer ticket tracking.
- `admin.py` — Administrator dashboard.

### 2. AI Layer — `ai/`

Responsible for LLM integration and tool execution:
- `llm.py` — Groq client and tool-calling execution loop.
- `prompts.py` — System instructions and conversation behavior.
- `tool_schemas.py` — Structured definitions of available customer-facing tools.
- `tools.py` — Tool argument validation and execution.

### 3. Service Layer — `services/`

Contains application business logic:
- `ticket_service.py` — Ticket creation, retrieval, updates, and tracking.
- `auth_service.py` — Authentication, identity validation, and role-based authorization.

### 4. Database Layer — `database/`

Responsible for database connectivity and persistence:
- `connection.py` — SQLAlchemy engine and database sessions.
- `models.py` — Database ORM models.
- `init_db.py` — Database initialization utility.

### 5. Configuration and Utilities

- `config/settings.py` — Environment and application configuration.
- `utils/validators.py` — Input validation.
- `utils/constants.py` — Shared statuses, priorities, and role definitions.

## AI Tool-Calling Workflow

The chatbot uses native Groq tool/function calling to interact with the ticket management backend.

The following customer-facing tools are available:

| Tool | Purpose |
|---|---|
| `create_ticket` | Create a new support ticket |
| `get_ticket` | Retrieve a ticket |
| `update_ticket` | Update permitted ticket information |
| `track_ticket_status` | Retrieve the current ticket status |

### Execution Flow

1. The customer submits a natural-language request.
2. The request is sent to the Groq LLM.
3. The model determines whether a tool is required.
4. If required information is missing, the assistant asks a follow-up question.
5. The selected tool arguments are validated.
6. The application supplies the authenticated customer identity.
7. The ticket service executes the requested operation.
8. PostgreSQL stores or retrieves the actual ticket data.
9. The result is returned to the chatbot in a structured format.

Admin-only operations are handled separately by the administrator application and are not exposed as customer-facing LLM tools.

## Database Design

The application uses PostgreSQL with SQLAlchemy ORM.

The ticket model contains the following fields:

| Field | Description |
|---|---|
| `id` | Internal ticket identifier |
| `ticket_number` | Unique ticket reference |
| `customer_name` | Customer name |
| `customer_email` | Customer email address |
| `subject` | Ticket subject |
| `description` | Issue description |
| `category` | Ticket category |
| `priority` | Ticket priority |
| `status` | Current ticket status |
| `created_at` | Ticket creation timestamp |
| `updated_at` | Last update timestamp |

### Ticket Statuses

- `Open`
- `In Progress`
- `Resolved`
- `Closed`

### Ticket Priorities

- `Low`
- `Medium`
- `High`
- `Critical`

## Project Structure

```text
ai-support-ticket-assistant/
│
├── .github/
│   └── workflows/
│       └── tests.yml
│
├── .streamlit/
│   └── secrets.toml.example
│
├── ai/
│   ├── __init__.py
│   ├── llm.py
│   ├── prompts.py
│   ├── tool_schemas.py
│   └── tools.py
│
├── config/
│   └── settings.py
│
├── database/
│   ├── __init__.py
│   ├── connection.py
│   ├── models.py
│   └── init_db.py
│
├── services/
│   ├── __init__.py
│   ├── auth_service.py
│   └── ticket_service.py
│
├── ui/
│   ├── __init__.py
│   ├── admin.py
│   ├── chatbot.py
│   ├── dashboard.py
│   └── ticket_form.py
│
├── utils/
│   ├── constants.py
│   └── validators.py
│
├── tests/
│   ├── conftest.py
│   ├── test_ai_tools.py
│   ├── test_database.py
│   ├── test_ticket_service.py
│   ├── test_ui.py
│   ├── test_validators.py
│   └── test_workflows.py
│
├── .env.example
├── .gitignore
├── admin_app.py
├── app.py
├── customer_app.py
├── pytest.ini
├── README.md
└── requirements.txt
```

## Installation and Local Setup

### Prerequisites

- Python 3.11 or a compatible Python version.
- Git.
- A Groq API key.
- A PostgreSQL database (Neon PostgreSQL recommended).

### 1. Clone the Repository

```bash
git clone https://github.com/udhaya-dvs45/ai-support-ticket-assistant.git
cd ai-support-ticket-assistant
```

### 2. Create a Virtual Environment

**Windows:**
```powershell
python -m venv .venv
.venv\Scripts\activate
```

**Linux / macOS:**
```bash
python -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create a `.env` file in the project root using `.env.example` as a template.

Configure the following variables:

```env
DATABASE_URL=your_neon_postgresql_connection_string
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
ADMIN_USERNAME=your_admin_username
ADMIN_PASSWORD_HASH=your_admin_password_hash
SESSION_SECRET_KEY=your_random_session_secret
```

**Important:**
- Replace placeholders with your actual configuration values.
- Use a PostgreSQL connection string with SSL enabled where required.
- Generate the administrator password hash using the application's `hash_password()` helper.
- Keep `.env` private and never commit it to GitHub.
- `SESSION_SECRET_KEY` is used for signing and verifying customer session tokens.

### 5. Initialize the Database

Run the database initialization utility:

```bash
python -m database.init_db
```

This verifies the database connection and creates the registered database tables.

### 6. Run the Customer Portal

Open a terminal and execute:

```bash
streamlit run customer_app.py
```

The customer portal will run locally at:
`http://localhost:8501`

### 7. Run the Admin Portal

Open a second terminal, activate the virtual environment, and execute:

```bash
streamlit run admin_app.py --server.port 8502
```

The admin portal will run locally at:
`http://localhost:8502`

## Administrator Password Hash Generation

The application supports PBKDF2-SHA256 password hashes for administrator authentication.

Generate a hash locally using:

```bash
python -c "from getpass import getpass; from services.auth_service import hash_password; print(hash_password(getpass('Admin password: ')))"
```

Copy the generated hash into your private `.env` file as `ADMIN_PASSWORD_HASH`. Do not publish the hash or the original password.

## Testing

The project includes automated tests for database operations, ticket services, AI tools, validation, authentication, and application workflows.

Run the complete test suite:

```bash
python -m pytest -v
```

Run tests with coverage:

```bash
python -m pytest --cov=services --cov=utils --cov-report=term-missing
```

### Latest Test Results

| Metric | Result |
|---|---|
| Total tests | `142` |
| Passed | `142` |
| Failed | `0` |
| Reported coverage | `82%` |

Coverage and test counts describe the recorded test run and may change as the project evolves.

## Deployment

Both applications are deployed independently using Streamlit Community Cloud.

| Portal | Main File | Deployment |
|---|---|---|
| Customer | `customer_app.py` | [Customer Portal](https://ai-support-ticket-customer.streamlit.app/) |
| Administrator | `admin_app.py` | [Admin Portal](https://ai-support-ticket-manager.streamlit.app/) |

Both deployments use:
- The same GitHub repository.
- The `main` branch.
- The same Neon PostgreSQL database.
- The same Groq API configuration.

Configure the required environment variables separately in each application's Streamlit Cloud Secrets settings. Never upload `.env` or actual credentials to GitHub.

## Security Considerations and Limitations

- Customer and administrator interfaces are maintained as separate applications.
- Ticket service operations enforce customer ownership checks.
- Customer-facing AI tool schemas do not expose administrator-only operations.
- Administrator operations require an authenticated administrator identity.
- Administrator passwords can be verified using PBKDF2-SHA256 hashes.
- Database credentials and API keys are supplied through environment variables or deployment secrets.
- **Customer authentication limitation:** The current customer portal supports an email-only demo sign-in as well as signed customer session tokens. Email-only demo sign-in does not independently verify ownership of the entered email address. Production deployment should use a real identity verification mechanism, such as email OTP or OAuth, before granting access to customer-specific records.
- This project is intended as a recruitment assessment and demonstration. Additional production hardening, including verified customer authentication, should be completed before handling sensitive real-world customer information.

## Future Enhancements

- Email OTP-based customer authentication.
- OAuth integration.
- Automated email notifications for ticket updates.
- Ticket assignment to support agents.
- Advanced analytics and reporting.
- Conversation history persistence.
- More comprehensive monitoring and audit logging.

## Author

**Udhaya Kiran S**  
GitHub: [udhaya-dvs45](https://github.com/udhaya-dvs45)

## License

This project was developed as part of an AI/ML Developer recruitment assessment. Add an explicit open-source license before permitting reuse or redistribution.
