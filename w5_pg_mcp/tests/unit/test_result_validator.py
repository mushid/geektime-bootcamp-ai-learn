"""Unit tests for ResultValidator."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion, ChatCompletionMessage
from openai.types.chat.chat_completion import Choice

from pg_mcp.config.settings import OpenAIConfig, ValidationConfig
from pg_mcp.models.errors import LLMError, LLMTimeoutError, LLMUnavailableError
from pg_mcp.services.result_validator import ResultValidator


class TestResultValidator:
    """Test result validation logic."""

    @pytest.fixture
    def openai_config(self) -> OpenAIConfig:
        """Create test OpenAI config."""
        return OpenAIConfig(api_key="sk-test", model="gpt-4")

    @pytest.fixture
    def validation_config(self) -> ValidationConfig:
        """Create test validation config."""
        return ValidationConfig(enabled=True, confidence_threshold=70)

    @pytest.fixture
    def mock_openai_response(self) -> ChatCompletion:
        """Create a mock OpenAI chat completion response."""
        message = ChatCompletionMessage(
            content=json.dumps({
                "confidence": 85,
                "explanation": "Results match the question well",
                "suggestion": None
            }),
            role="assistant"
        )
        choice = Choice(finish_reason="stop", index=0, message=message)
        response = MagicMock(spec=ChatCompletion)
        response.choices = [choice]
        response.model_dump.return_value = {"choices": [{"message": {"content": message.content}}]}
        return response

    @pytest.fixture
    def validator(
        self,
        openai_config: OpenAIConfig,
        validation_config: ValidationConfig
    ) -> ResultValidator:
        """Create validator with mocked OpenAI client."""
        with patch("pg_mcp.services.result_validator.AsyncOpenAI") as mock_openai:
            # Setup the mock client instance
            mock_client = AsyncMock()
            mock_openai.return_value = mock_client
            
            validator = ResultValidator(openai_config, validation_config)
            validator.client = mock_client  # Ensure client is our mock
            return validator

    @pytest.mark.asyncio
    async def test_validation_disabled(
        self,
        openai_config: OpenAIConfig
    ) -> None:
        """Test that validation is skipped when disabled."""
        config = ValidationConfig(enabled=False)
        validator = ResultValidator(openai_config, config)
        
        result = await validator.validate(
            question="test",
            sql="SELECT 1",
            results=[],
            row_count=0
        )
        
        assert result.confidence == 100
        assert result.is_acceptable is True
        assert "disabled" in result.explanation.lower()

    @pytest.mark.asyncio
    async def test_validation_success(
        self,
        validator: ResultValidator,
        mock_openai_response: ChatCompletion
    ) -> None:
        """Test successful validation with high confidence."""
        validator.client.chat.completions.create.return_value = mock_openai_response

        result = await validator.validate(
            question="Count users",
            sql="SELECT count(*) FROM users",
            results=[{"count": 10}],
            row_count=1
        )

        assert result.confidence == 85
        assert result.is_acceptable is True
        assert result.explanation == "Results match the question well"
        validator.client.chat.completions.create.assert_called_once()

    @pytest.mark.asyncio
    async def test_validation_low_confidence(
        self,
        validator: ResultValidator,
        mock_openai_response: ChatCompletion
    ) -> None:
        """Test validation failure due to low confidence."""
        # Update mock response with low confidence
        mock_openai_response.choices[0].message.content = json.dumps({
            "confidence": 40,
            "explanation": "Does not seem to answer the question",
            "suggestion": "Check WHERE clause"
        })
        validator.client.chat.completions.create.return_value = mock_openai_response

        # Use config with threshold 70
        validator.validation_config.confidence_threshold = 70

        result = await validator.validate(
            question="Count active users",
            sql="SELECT count(*) FROM users",  # Missing WHERE
            results=[{"count": 100}],
            row_count=1
        )

        assert result.confidence == 40
        assert result.is_acceptable is False
        assert result.suggestion == "Check WHERE clause"

    @pytest.mark.asyncio
    async def test_validation_json_error(
        self,
        validator: ResultValidator,
        mock_openai_response: ChatCompletion
    ) -> None:
        """Test handling of invalid JSON response from LLM."""
        # Return invalid JSON
        mock_openai_response.choices[0].message.content = "Not a JSON content"
        validator.client.chat.completions.create.return_value = mock_openai_response

        result = await validator.validate(
            question="test",
            sql="SELECT 1",
            results=[],
            row_count=0
        )

        assert result.confidence == 60  # Default fallback
        assert result.is_acceptable is False
        assert "parsing failed" in result.explanation.lower()

    @pytest.mark.asyncio
    async def test_validation_api_timeout(self, validator: ResultValidator) -> None:
        """Test handling of API timeout."""
        validator.client.chat.completions.create.side_effect = TimeoutError("Request timed out")

        with pytest.raises(LLMTimeoutError) as exc_info:
            await validator.validate(
                question="test",
                sql="SELECT 1",
                results=[],
                row_count=0
            )
        
        assert "timed out" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_validation_api_auth_error(self, validator: ResultValidator) -> None:
        """Test handling of API authentication error."""
        validator.client.chat.completions.create.side_effect = Exception("Authentication failed for API key")

        with pytest.raises(LLMUnavailableError) as exc_info:
            await validator.validate(
                question="test",
                sql="SELECT 1",
                results=[],
                row_count=0
            )
        
        assert "authentication failed" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_validation_api_rate_limit(self, validator: ResultValidator) -> None:
        """Test handling of API rate limit error."""
        validator.client.chat.completions.create.side_effect = Exception("Rate limit exceeded")

        with pytest.raises(LLMUnavailableError) as exc_info:
            await validator.validate(
                question="test",
                sql="SELECT 1",
                results=[],
                row_count=0
            )
        
        assert "rate limit" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_validation_empty_response(
        self,
        validator: ResultValidator,
        mock_openai_response: ChatCompletion
    ) -> None:
        """Test handling of empty response from OpenAI."""
        metrics_mock = MagicMock()
        mock_openai_response.choices = []
        validator.client.chat.completions.create.return_value = mock_openai_response

        with pytest.raises(LLMError) as exc_info:
            await validator.validate(
                question="test",
                sql="SELECT 1",
                results=[],
                row_count=0
            )
        
        assert "empty response" in str(exc_info.value).lower()
