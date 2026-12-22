from __future__ import annotations

from urllib.parse import quote

import httpx
from pushikoo_sdk import PluginError


class GitHubAPIClient:
    """Small async GitHub REST client with bounded connect/read times."""

    BASE_URL = "https://api.github.com"
    API_VERSION = "2022-11-28"
    TIMEOUT = httpx.Timeout(connect=5.0, read=20.0, write=10.0, pool=5.0)

    def __init__(
        self,
        token: str | None = None,
        proxy: str | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.token = token or None
        self.proxy = proxy
        self.transport = transport

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": self.API_VERSION,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    async def _get(self, path: str, *, params: dict | None = None) -> object:
        try:
            async with httpx.AsyncClient(
                base_url=self.BASE_URL,
                headers=self._headers(),
                timeout=self.TIMEOUT,
                proxy=self.proxy,
                trust_env=False,
                transport=self.transport,
            ) as client:
                response = await client.get(path, params=params)
        except httpx.TimeoutException:
            raise PluginError(
                "upstream_timeout", "GitHub API request timed out", retryable=True
            ) from None
        except httpx.TransportError:
            raise PluginError(
                "upstream_unavailable",
                "GitHub API could not be reached",
                retryable=True,
            ) from None

        status = response.status_code
        if status == 404:
            raise PluginError("not_found", "GitHub commit or repository was not found")
        if status in (403, 429):
            rate_limited = (
                status == 429
                or response.headers.get("retry-after") is not None
                or response.headers.get("x-ratelimit-remaining", "").strip() == "0"
            )
            raise PluginError(
                "upstream_rate_limited" if rate_limited else "upstream_forbidden",
                "GitHub API rate limit exceeded"
                if rate_limited
                else f"GitHub API returned HTTP {status}",
                retryable=rate_limited,
            )
        if 500 <= status <= 599:
            raise PluginError(
                "upstream_server_error",
                f"GitHub API returned HTTP {status}",
                retryable=True,
            )
        if status != 200:
            raise PluginError(
                "upstream_http_error", f"GitHub API returned HTTP {status}"
            )
        try:
            return response.json()
        except ValueError:
            raise PluginError(
                "upstream_invalid_response",
                "GitHub API returned invalid JSON",
                retryable=True,
            ) from None

    async def get_commits(self, repo: str, *, per_page: int = 30) -> list[dict]:
        data = await self._get(
            f"/repos/{quote(repo, safe='/')}/commits", params={"per_page": per_page}
        )
        if not isinstance(data, list) or any(
            not isinstance(item, dict) for item in data
        ):
            raise PluginError(
                "upstream_invalid_response",
                "GitHub API returned an invalid commit list",
                retryable=True,
            )
        return data

    async def get_commit(self, repo: str, sha: str) -> dict:
        data = await self._get(
            f"/repos/{quote(repo, safe='/')}/commits/{quote(sha, safe='')}"
        )
        if not isinstance(data, dict):
            raise PluginError(
                "upstream_invalid_response",
                "GitHub API returned an invalid commit",
                retryable=True,
            )
        return data
