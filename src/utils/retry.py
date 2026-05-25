"""HTTP 重試策略：tenacity-based decorator。

策略（依規格）：
- 最多 3 次
- exponential backoff: 1s, 2s, 4s
- 只對 429 / 5xx / timeout / network error 重試
- 4xx 其他（404 等）不重試，直接 raise
"""

import httpx
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code == 429 or 500 <= code < 600
    return isinstance(exc, (httpx.TimeoutException, httpx.NetworkError))


http_retry = retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=4),
    retry=retry_if_exception(_is_retryable),
    reraise=True,
)
