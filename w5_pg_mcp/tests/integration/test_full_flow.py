"""Integration tests for full query flow using mocks."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from pg_mcp.models.query import ResultValidationResult, ValidationResult
from pg_mcp.models.schema import DatabaseSchema
from pg_mcp.server import lifespan, mcp, query
from pg_mcp.config.settings import Settings, DatabaseConfig, OpenAIConfig


@pytest.fixture
def mock_server_dependencies():
    """Patch all server dependencies to avoid external calls."""
    with patch("pg_mcp.server.Settings") as mock_settings_cls, \
         patch("pg_mcp.server.create_pools", new_callable=AsyncMock) as mock_create_pools, \
         patch("pg_mcp.server.create_pool", new_callable=AsyncMock) as mock_create_pool, \
         patch("pg_mcp.server.SchemaCache") as mock_schema_cache_cls, \
         patch("pg_mcp.server.SQLGenerator") as mock_sql_generator_cls, \
         patch("pg_mcp.server.ResultValidator") as mock_result_validator_cls, \
         patch("pg_mcp.server.MetricsCollector") as mock_metrics_cls:

        # Setup Settings
        mock_settings = MagicMock()
        mock_settings.environment = "development"
        mock_settings.observability = MagicMock()
        mock_settings.observability.log_level = "INFO"
        mock_settings.observability.log_format = "text"
        mock_settings.observability.metrics_enabled = False
        
        mock_settings.database = DatabaseConfig(
            name="test_db", 
            host="localhost",
            port=5432,
            user="test",
            password="test"
        )
        mock_settings.all_databases = [mock_settings.database]
        mock_settings.openai = OpenAIConfig(api_key="sk-test", model="gpt-4")
        mock_settings.security = MagicMock()
        mock_settings.security.blocked_functions = set()
        mock_settings.security.blocked_tables = []
        mock_settings.security.blocked_columns = []
        mock_settings.security.allow_explain = False
        # SQLExecutor defaults
        mock_settings.security.max_execution_time = 30.0
        mock_settings.security.max_rows = 100
        mock_settings.security.safe_search_path = "public"
        mock_settings.security.readonly_role = None

        mock_settings.validation = MagicMock()
        mock_settings.validation.max_question_length = 1000
        mock_settings.validation.enabled = True
        mock_settings.resilience = MagicMock()
        mock_settings.resilience.circuit_breaker_threshold = 5
        mock_settings.resilience.circuit_breaker_timeout = 60
        mock_settings.resilience.max_retries = 3
        mock_settings.cache = MagicMock()
        mock_settings.cache.enabled = False

        mock_settings_cls.return_value = mock_settings

        # Setup Connection Mock (for SQLExecutor)
        mock_connection = MagicMock()
        mock_connection.fetch = AsyncMock(return_value=[{"test_value": 1}])
        mock_connection.fetchval = AsyncMock(return_value=1)
        
        # Mock transaction context manager
        mock_transaction_ctx = MagicMock()
        mock_transaction_ctx.__aenter__ = AsyncMock(return_value=None)
        mock_transaction_ctx.__aexit__ = AsyncMock(return_value=None)
        mock_connection.transaction.return_value = mock_transaction_ctx

        # Mock execute (used for SET statements)
        mock_connection.execute = AsyncMock(return_value=None)

        # Setup Pool Mock
        mock_pool = MagicMock()
        # acquire returns strict context manager structure
        mock_pool.acquire.return_value.__aenter__ = AsyncMock(return_value=mock_connection)
        mock_pool.acquire.return_value.__aexit__ = AsyncMock(return_value=None)
        
        mock_create_pools.return_value = {"test_db": mock_pool}
        mock_create_pool.return_value = mock_pool

        # Setup Schema Cache
        mock_schema_cache = MagicMock()
        mock_schema_cache.load = AsyncMock(return_value=DatabaseSchema(
            database_name="test_db",
            tables=[]
        ))
        mock_schema_cache.stop_auto_refresh = AsyncMock()
        mock_schema_cache_cls.return_value = mock_schema_cache

        # Setup SQL Generator
        mock_generator = MagicMock()
        mock_generator.generate = AsyncMock(return_value="SELECT 1")
        mock_sql_generator_cls.return_value = mock_generator

        # Setup Result Validator
        mock_validator = MagicMock()
        mock_validator.validate = AsyncMock(return_value=ResultValidationResult(
            confidence=95,
            explanation="Validated",
            is_acceptable=True
        ))
        mock_result_validator_cls.return_value = mock_validator

        # Return bundle of mocks
        yield {
            "settings": mock_settings,
            "pool": mock_pool,
            "connection": mock_connection,
            "generator": mock_generator,
            "validator": mock_validator,
        }


class TestFullQueryFlow:
    """Integration tests for complete query flow through all components."""

    @pytest.mark.asyncio
    async def test_simple_query_execution(self, mock_server_dependencies):
        """Test simple query execution through complete flow."""
        mocks = mock_server_dependencies
        mocks["generator"].generate.return_value = "SELECT 1 as test_value"
        # Set return value on connection since SQLExecutor uses it
        mocks["connection"].fetch.return_value = [{"test_value": 1}]

        async with lifespan(mcp):
            result = await query(
                question="SELECT 1 as test_value",
                return_type="result",
            )

            # Verify response
            assert result["success"] is True
            assert result["data"]["rows"] == [{"test_value": 1}]
            # QueryResult calculates row_count from rows if not explicitly set
            assert result["data"]["row_count"] == 1
            assert result["tokens_used"] == 0

    @pytest.mark.asyncio
    async def test_query_with_validation(self, mock_server_dependencies):
        """Test query execution with result validation."""
        mocks = mock_server_dependencies
        mocks["generator"].generate.return_value = "SELECT count(*) FROM tables"
        mocks["connection"].fetch.return_value = [{"count": 5}]
        mocks["validator"].validate.return_value = ResultValidationResult(
            confidence=90,
            explanation="Matches well",
            is_acceptable=True
        )

        async with lifespan(mcp):
            result = await query(
                question="Count all tables",
                return_type="result",
            )

            assert result["success"] is True
            assert result["confidence"] == 90
            assert result["generated_sql"] == "SELECT count(*) FROM tables"

    @pytest.mark.asyncio
    async def test_sql_only_mode(self, mock_server_dependencies):
        """Test SQL generation without execution."""
        mocks = mock_server_dependencies
        mocks["generator"].generate.return_value = "SELECT * FROM schema"

        async with lifespan(mcp):
            result = await query(
                question="Show schema",
                return_type="sql",
            )

            assert result["success"] is True
            assert result["generated_sql"] == "SELECT * FROM schema"
            assert result["data"] is None
            # Fetch should not be called
            mocks["connection"].fetch.assert_not_called()

    @pytest.mark.asyncio
    async def test_security_rejection(self, mock_server_dependencies):
        """Test security validation rejects dangerous queries."""
        mocks = mock_server_dependencies
        mocks["generator"].generate.return_value = "DROP TABLE users"

        async with lifespan(mcp):
            result = await query(
                question="Drop users table",
                return_type="result",
            )
            
            assert result["success"] is False
            # Check for security violation error (lowercase code)
            assert result["error"]["code"] == "security_violation"
            assert "not allowed" in result["error"]["message"] or "blocked" in result["error"]["message"]

    @pytest.mark.asyncio
    async def test_schema_cache_usage(self, mock_server_dependencies):
        """Test that schema cache is loaded."""
        mocks = mock_server_dependencies
        mocks["generator"].generate.return_value = "SELECT 1"
        mocks["connection"].fetch.return_value = [{"col": 1}]
        
        async with lifespan(mcp):
            await query("test", return_type="sql")
            # Just verify it didn't crash
            pass

    @pytest.mark.asyncio
    async def test_concurrent_queries(self, mock_server_dependencies):
        """Test handling of concurrent queries."""
        mocks = mock_server_dependencies
        mocks["generator"].generate.return_value = "SELECT 1"
        mocks["connection"].fetch.return_value = [{"col": 1}]

        async with lifespan(mcp):
            queries = [query(question=f"Q{i}", return_type="sql") for i in range(5)]
            results = await asyncio.gather(*queries)
            
            assert len(results) == 5
            for res in results:
                assert res["success"] is True

    @pytest.mark.asyncio
    async def test_runtime_error_handling(self, mock_server_dependencies):
        """Test runtime error in execution."""
        mocks = mock_server_dependencies
        mocks["generator"].generate.return_value = "SELECT fail"
        # Simulate execution failure
        mocks["connection"].fetch.side_effect = Exception("DB Connection Failed")

        async with lifespan(mcp):
            result = await query("test", return_type="result")
            
            assert result["success"] is False
            # Expect lowercase error codes
            assert result["error"]["code"] in ["database_error", "internal_error"]
            assert "DB Connection Failed" in result["error"]["message"] or "Internal server error" in result["error"]["message"]
