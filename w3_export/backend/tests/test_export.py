import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock
from app.main import app
from app.models.schemas import QueryResult, QueryColumn
from app.models.database import DatabaseConnection, DatabaseType

client = TestClient(app)

from app.database import get_session

@pytest.fixture
def mock_session():
    session = MagicMock()
    app.dependency_overrides[get_session] = lambda: session
    yield session
    app.dependency_overrides = {}

@pytest.fixture
def mock_execute_query():
    with patch("app.api.v1.queries.execute_query_with_service") as mock:
        yield mock

def test_export_csv(mock_session, mock_execute_query):
    # Mock database connection
    mock_connection = DatabaseConnection(
        name="test_db",
        url="postgresql://user:pass@localhost/db",
        db_type=DatabaseType.POSTGRESQL
    )
    mock_session.exec.return_value.first.return_value = mock_connection

    # Mock query result
    mock_execute_query.return_value = QueryResult(
        columns=[
            QueryColumn(name="id", dataType="integer"),
            QueryColumn(name="name", dataType="text")
        ],
        rows=[
            {"id": 1, "name": "Alice"},
            {"id": 2, "name": "Bob"}
        ],
        rowCount=2,
        executionTimeMs=10,
        sql="SELECT * FROM users"
    )

    response = client.post(
        "/api/v1/dbs/test_db/export",
        json={"sql": "SELECT * FROM users", "format": "csv"}
    )

    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "attachment; filename=export_test_db.csv" in response.headers["content-disposition"]
    
    content = response.text
    # Normalizing line endings for comparison
    lines = content.strip().split('\r\n')
    assert lines[0] == "id,name"
    assert "1,Alice" in lines
    assert "2,Bob" in lines

def test_export_json(mock_session, mock_execute_query):
    # Mock database connection
    mock_connection = DatabaseConnection(
        name="test_db",
        url="postgresql://user:pass@localhost/db",
        db_type=DatabaseType.POSTGRESQL
    )
    mock_session.exec.return_value.first.return_value = mock_connection

    # Mock query result
    mock_execute_query.return_value = QueryResult(
        columns=[
            QueryColumn(name="id", dataType="integer"),
            QueryColumn(name="name", dataType="text")
        ],
        rows=[
            {"id": 1, "name": "Alice"},
            {"id": 2, "name": "Bob"}
        ],
        rowCount=2,
        executionTimeMs=10,
        sql="SELECT * FROM users"
    )

    response = client.post(
        "/api/v1/dbs/test_db/export",
        json={"sql": "SELECT * FROM users", "format": "json"}
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert "attachment; filename=export_test_db.json" in response.headers["content-disposition"]
    
    import json
    data = response.json()
    assert len(data) == 2
    assert data[0]["id"] == 1
    assert data[0]["name"] == "Alice"

def test_export_invalid_format(mock_session, mock_execute_query):
    # Mock database connection
    mock_connection = DatabaseConnection(
        name="test_db",
        url="postgresql://user:pass@localhost/db",
        db_type=DatabaseType.POSTGRESQL
    )
    mock_session.exec.return_value.first.return_value = mock_connection

    response = client.post(
        "/api/v1/dbs/test_db/export",
        json={"sql": "SELECT * FROM users", "format": "xml"}
    )

    assert response.status_code == 400
    assert "Unsupported format" in response.json()["detail"]
