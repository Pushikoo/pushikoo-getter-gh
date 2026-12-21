from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from importlib.metadata import version
from typing import Annotated

from pushikoo_sdk import (
    Author,
    Fetched,
    FetchError,
    Getter,
    Gone,
    Message,
    PluginError,
    create_app,
)
from pushikoo_sdk.context import CallContext
from pushikoo_sdk.markdown import escape
from pushikoo_sdk.plugin import FetchItem
from pydantic import BaseModel, Field

from .api import GitHubAPIClient

Credential = Annotated[str, Field(json_schema_extra={"writeOnly": True})]


class AdapterConfig(BaseModel):
    """Plugin-level GitHub token aliases; values are secrets."""

    auth: dict[str, Credential] = Field(
        default_factory=lambda: {"default": ""},
        description="GitHub API tokens keyed by alias.",
    )


class InstanceConfig(BaseModel):
    """Repository and token alias for a monitored instance."""

    repo: str = Field(default="", description="Repository path, e.g. owner/repo")
    commit: bool = Field(default=True, description="Enable commit monitoring")
    auth: str = Field(default="default", description="Token alias from plugin config")


type Context = CallContext[AdapterConfig, InstanceConfig]


class GithubGetter(Getter):
    name = "pushikoo-getter-gh"
    version = version(name)
    config_model = AdapterConfig
    instance_config_model = InstanceConfig
    default_timeout_seconds = 120

    def _api(self, ctx: Context) -> GitHubAPIClient:
        token = ctx.config.auth.get(ctx.instance_config.auth, "")
        proxies = ctx.proxy or {}
        return GitHubAPIClient(
            token=token,
            proxy=proxies.get("https") or proxies.get("http") or proxies.get("all"),
        )

    @staticmethod
    def _repo(ctx: Context) -> str:
        repo = ctx.instance_config.repo.strip().strip("/")
        if not repo:
            raise PluginError(
                "invalid_config", "A GitHub repository must be configured"
            )
        parts = repo.split("/")
        if len(parts) != 2 or any(not part or part in {".", ".."} for part in parts):
            raise PluginError(
                "invalid_config", "Repository must use the owner/repo format"
            )
        return repo

    async def list(self, ctx: Context) -> list[str]:
        if not ctx.instance_config.commit:
            return []
        repo = self._repo(ctx)
        commits = await self._api(ctx).get_commits(repo)
        return [
            sha
            for commit in commits
            if isinstance(sha := commit.get("sha"), str) and sha
        ]

    @staticmethod
    def _message(repo: str, sha: str, data: dict) -> Message:
        commit = data.get("commit")
        if not isinstance(commit, dict):
            raise PluginError(
                "upstream_invalid_response", "GitHub commit metadata is missing"
            )
        committer = commit.get("committer") or {}
        author_data = commit.get("author") or {}
        if not isinstance(committer, dict) or not isinstance(author_data, dict):
            raise PluginError(
                "upstream_invalid_response", "GitHub commit metadata is malformed"
            )
        timestamp = committer.get("date") or author_data.get("date")
        message = commit.get("message")
        if not isinstance(message, str) or not isinstance(timestamp, str):
            raise PluginError(
                "upstream_invalid_response", "GitHub commit metadata is incomplete"
            )
        try:
            ts = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            raise PluginError(
                "upstream_invalid_response", "GitHub commit timestamp is invalid"
            ) from None
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)

        api_author = data.get("author") or {}
        login = api_author.get("login") if isinstance(api_author, dict) else None
        name = author_data.get("name") if isinstance(author_data, dict) else None
        if not name and isinstance(login, str):
            name = login
        author = Author(id=login, name=name) if login or name else None
        return Message(
            source_id=sha,
            ts=ts,
            title=f"GitHub repository {repo} has a new commit",
            author=author,
            urls=[f"https://github.com/{repo}/commit/{sha}"],
            body=escape(message),
        )

    async def fetch(self, ctx: Context, ids: list[str]) -> list[FetchItem]:
        repo = self._repo(ctx)
        api = self._api(ctx)
        semaphore = asyncio.Semaphore(10)

        async def fetch_one(sha: str) -> FetchItem:
            async with semaphore:
                try:
                    data = await api.get_commit(repo, sha)
                    message = self._message(repo, sha, data)
                except PluginError as exc:
                    if exc.error.code == "not_found":
                        return Gone(id=sha)
                    return FetchError(id=sha, error=exc.error)
                return Fetched(id=sha, covers=[sha], message=message)

        return list(await asyncio.gather(*(fetch_one(sha) for sha in ids)))


app = create_app(GithubGetter())
