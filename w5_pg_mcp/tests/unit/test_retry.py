"""Unit tests for retry logic."""

import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest

from pg_mcp.resilience.retry import RetryExhaustedError, retry_async, with_retry


class TestRetry:
    """Test cases for retry utilities."""

    @pytest.mark.asyncio
    async def test_with_retry_success(self) -> None:
        """Should return result on success without retries."""
        mock_func = AsyncMock(return_value="success")

        result = await with_retry(mock_func)

        assert result == "success"
        assert mock_func.call_count == 1

    @pytest.mark.asyncio
    async def test_with_retry_eventual_success(self) -> None:
        """Should retry on failure and eventually succeed."""
        mock_func = AsyncMock(side_effect=[ValueError("fail"), "success"])

        # Use small delay for testing
        result = await with_retry(
            mock_func, 
            max_retries=3, 
            retry_delay=0.01, 
            retryable_exceptions=(ValueError,)
        )

        assert result == "success"
        assert mock_func.call_count == 2

    @pytest.mark.asyncio
    async def test_with_retry_exhausted(self) -> None:
        """Should raise RetryExhaustedError when retries are exhausted."""
        mock_func = AsyncMock(side_effect=ValueError("fail"))

        with pytest.raises(RetryExhaustedError) as exc_info:
            await with_retry(
                mock_func, 
                max_retries=2, 
                retry_delay=0.01,
                retryable_exceptions=(ValueError,)
            )

        assert "failed after 2 retries" in str(exc_info.value)
        assert mock_func.call_count == 3  # Initial + 2 retries

    @pytest.mark.asyncio
    async def test_with_retry_non_retryable_exception(self) -> None:
        """Should raise immediate exception if not in retryable list."""
        mock_func = AsyncMock(side_effect=TypeError("fail"))

        with pytest.raises(TypeError):
            await with_retry(
                mock_func, 
                retryable_exceptions=(ValueError,)
            )

        assert mock_func.call_count == 1

    @pytest.mark.asyncio
    async def test_retry_async_decorator(self) -> None:
        """Decorator should apply retry logic correctly."""
        mock_impl = AsyncMock(side_effect=[ValueError("fail"), "success"])

        @retry_async(max_retries=2, retry_delay=0.01, retryable_exceptions=(ValueError,))
        async def decorated_func():
            return await mock_impl()

        result = await decorated_func()
        
        assert result == "success"
        assert mock_impl.call_count == 2

    @pytest.mark.asyncio
    async def test_backoff_factor(self) -> None:
        """Should apply backoff factor to delay."""
        mock_func = AsyncMock(side_effect=[ValueError("fail"), ValueError("fail"), "success"])
        
        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            await with_retry(
                mock_func, 
                max_retries=3, 
                retry_delay=0.1, 
                backoff_factor=2.0,
                retryable_exceptions=(ValueError,)
            )

            # Check sleep calls
            assert mock_sleep.call_count == 2
            # First sleep: 0.1
            mock_sleep.assert_any_call(0.1)
            # Second sleep: 0.1 * 2.0 = 0.2
            mock_sleep.assert_any_call(0.2)
