#!/usr/bin/env python3
"""Script to properly fix test_orchestrator.py with helper functions and updated signatures."""

import re

# Read the file
with open("tests/unit/test_orchestrator.py", "r") as f:
    content = f.read()

# Add both helper functions after imports
helper_functions = '''

def create_mock_rate_limiter() -> MagicMock:
    """Create a mock rate limiter with proper context manager support."""
    mock_limiter = MagicMock()  # Don't use spec to allow dynamic attributes
    # Mock the context managers for llm() and query()
    mock_limiter.llm.return_value.__aenter__ = AsyncMock(return_value=None)
    mock_limiter.llm.return_value.__aexit__ = AsyncMock(return_value=None)
    mock_limiter.query.return_value.__aenter__ = AsyncMock(return_value=None)
    mock_limiter.query.return_value.__aexit__ = AsyncMock(return_value=None)
    return mock_limiter


def create_mock_metrics() -> MagicMock:
    """Create a mock metrics collector with all required methods."""
    mock_metrics = MagicMock(spec=MetricsCollector)
    mock_metrics.record_db_query = MagicMock()
    mock_metrics.increment_query_request = MagicMock()
    mock_metrics.increment_llm_call = MagicMock()
    return mock_metrics

'''

# Insert helper functions after the imports (before first class)
content = content.replace(
    "from pg_mcp.services.orchestrator import QueryOrchestrator\n\n\nclass TestDatabaseResolution:",
    f"from pg_mcp.services.orchestrator import QueryOrchestrator{helper_functions}\nclass TestDatabaseResolution:"
)

# Replace sql_executor=MagicMock() with sql_executors
content = re.sub(
    r'sql_executor=MagicMock\(\),',
    'sql_executors={"test_db": MagicMock()},',
    content
)

# Replace sql_executor=mock_executor
content = re.sub(
    r'sql_executor=mock_executor,',
    'sql_executors={"test_db": mock_executor},',
    content
)

# Add metrics and rate_limiter before closing parenthesis
# Match validation_config=ValidationConfig(...), followed by whitespace and )
content = re.sub(
    r'(validation_config=ValidationConfig\([^)]*\),)\n(\s+)\)',
    r'\1\n\2metrics=create_mock_metrics(),\n\2rate_limiter=create_mock_rate_limiter(),\n\2)',
    content
)

# Write the updated content
with open("tests/unit/test_orchestrator.py", "w") as f:
    f.write(content)

print("Successfully updated test_orchestrator.py with helper functions")
