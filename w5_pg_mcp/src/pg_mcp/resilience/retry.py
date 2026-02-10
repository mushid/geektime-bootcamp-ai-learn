"""Retry and backoff utilities for PostgreSQL MCP Server.

This module provides configurable retry logic with exponential backoff
for resilient operation handling.
"""

import asyncio
import functools
import logging
from collections.abc import Awaitable, Callable
from typing import Any, ParamSpec, TypeVar

logger = logging.getLogger(__name__)

P = ParamSpec("P")
R = TypeVar("R")


class RetryExhaustedError(Exception):
    """Raised when all retry attempts are exhausted."""

    def __init__(self, message: str, last_error: Exception | None = None) -> None:
        super().__init__(message)
        self.last_error = last_error


async def with_retry(
    func: Callable[..., Awaitable[R]],
    *args: Any,
    max_retries: int = 3,
    retry_delay: float = 1.0,
    backoff_factor: float = 2.0,
    retryable_exceptions: tuple[type[Exception], ...] = (Exception,),
    operation_name: str = "operation",
    **kwargs: Any,
) -> R:
    """Execute an async function with retry and exponential backoff.

    Args:
        func: Async function to execute.
        *args: Positional arguments for the function.
        max_retries: Maximum number of retry attempts.
        retry_delay: Initial delay between retries in seconds.
        backoff_factor: Multiplier for delay after each retry.
        retryable_exceptions: Tuple of exception types that trigger a retry.
        operation_name: Name for logging purposes.
        **kwargs: Keyword arguments for the function.

    Returns:
        The result of the function call.

    Raises:
        RetryExhaustedError: If all retries are exhausted.
        Exception: If a non-retryable exception is raised.
    """
    last_error: Exception | None = None
    delay = retry_delay

    for attempt in range(max_retries + 1):
        try:
            return await func(*args, **kwargs)
        except retryable_exceptions as e:
            last_error = e
            if attempt < max_retries:
                logger.warning(
                    "Retry %d/%d for %s after error: %s. "
                    "Waiting %.1fs before next attempt.",
                    attempt + 1,
                    max_retries,
                    operation_name,
                    str(e),
                    delay,
                )
                await asyncio.sleep(delay)
                delay *= backoff_factor
            else:
                logger.error(
                    "All %d retries exhausted for %s. Last error: %s",
                    max_retries,
                    operation_name,
                    str(e),
                )
        except Exception:
            # Non-retryable exception, re-raise immediately
            raise

    raise RetryExhaustedError(
        f"Operation '{operation_name}' failed after {max_retries} retries",
        last_error=last_error,
    )


def retry_async(
    max_retries: int = 3,
    retry_delay: float = 1.0,
    backoff_factor: float = 2.0,
    retryable_exceptions: tuple[type[Exception], ...] = (Exception,),
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]:
    """Decorator for async functions with retry logic.

    Args:
        max_retries: Maximum number of retry attempts.
        retry_delay: Initial delay between retries in seconds.
        backoff_factor: Multiplier for delay after each retry.
        retryable_exceptions: Tuple of exception types that trigger a retry.

    Returns:
        Decorated async function with retry behavior.
    """

    def decorator(func: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            return await with_retry(
                func,
                *args,
                max_retries=max_retries,
                retry_delay=retry_delay,
                backoff_factor=backoff_factor,
                retryable_exceptions=retryable_exceptions,
                operation_name=func.__name__,
                **kwargs,
            )

        return wrapper

    return decorator
