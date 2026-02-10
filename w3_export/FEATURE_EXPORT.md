# Feature: Data Export

## Goal
Enable users to export database query results to CSV and JSON formats. This feature is an extension of the "Smart Database Query Tool" (Week 2) to support data portability and automation.

## Functional Requirements
1.  **Export Formats**: Support CSV and JSON.
2.  **API Endpoint**: A new API endpoint to trigger export and download the file.
3.  **Automation**: The export process should be scriptable or callable by an Agent.

## Technical Design

### Backend (FastAPI)

#### New Endpoint
`POST /api/v1/dbs/{name}/export`

**Request Body:**
```json
{
  "sql": "SELECT * FROM users LIMIT 10",
  "format": "csv"
}
```

**Response:**
- Returns a file stream (`StreamingResponse`).
- Content-Type: `text/csv` or `application/json`.
- Content-Disposition: `attachment; filename="export.{ext}"`.

#### Service Layer
- **Reuse Query Execution**: Utilize `execute_query_with_service` or `execute_query` from `app.services` to fetch data.
- **Formatting Logic**:
    - `csv`: Use Python's `csv` module or `pandas` (if available, otherwise standard lib is fine to avoid deps).
    - `json`: Use `json.dumps`.

### Automation & Agent Integration
- **One-Step Command**: A script (e.g., `scripts/export_query.py`) or a simple `curl` command can be used to execute and save the file in one go.
- **Agent Workflow**: An AI Agent can be given a tool definition `export_query(database, sql, format)` which maps to this API call.

## User Interaction (Mental Model)
1.  User asks: "Get me the top 10 users and save as CSV."
2.  Agent/Frontend translates to SQL: `SELECT * FROM users LIMIT 10`.
3.  Agent/Frontend calls `/export` endpoint with format `csv`.
4.  Browser/Client downloads the file.
