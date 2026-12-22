from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from importlib.metadata import version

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

from .api import GitHubAPIClient
from .config import AdapterConfig, InstanceConfig

type Context = CallContext[AdapterConfig, InstanceConfig]

logger = logging.getLogger(__name__)
UNKNOWN_TIME = "发布时间未知"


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
        return ctx.instance_config.repo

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
    def _detail(data: dict) -> tuple[datetime | None, str, str]:
        commit = data.get("commit", {})
        if not isinstance(commit, dict):
            raise PluginError(
                "upstream_invalid_response",
                "GitHub commit metadata is malformed",
                retryable=True,
            )
        committer = commit.get("committer", {})
        author_data = commit.get("author", {})
        if not isinstance(committer, dict) or not isinstance(author_data, dict):
            raise PluginError(
                "upstream_invalid_response",
                "GitHub commit metadata is malformed",
                retryable=True,
            )

        # None means unknown; the message then uses the time of fetching.
        ts = None
        timestamp = committer.get("date")
        try:
            ts = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        except (TypeError, ValueError):
            logger.warning(
                "GitHub 提交 %s 的提交时间缺失或格式异常，改用抓取时间。",
                data.get("sha"),
            )

        author = author_data.get("name", "")
        message = commit.get("message", "")
        if not isinstance(author, str) or not isinstance(message, str):
            raise PluginError(
                "upstream_invalid_response",
                "GitHub commit metadata is malformed",
                retryable=True,
            )
        return ts, author, message

    @staticmethod
    def _message(
        repo: str, commits: list[tuple[str, tuple[datetime | None, str, str]]]
    ) -> Message:
        shas = [sha for sha, _detail in commits]
        timestamp, author_name, _message = commits[-1][1]
        return Message(
            source_id=shas[0],
            ts=timestamp or datetime.now(UTC),
            title=f"Github仓库{repo}产生了新的提交",
            author=Author(name=author_name),
            urls=[f"https://github.com/{repo}/commit/{sha}" for sha in shas],
            body=escape("\n".join(detail[2] for _sha, detail in commits)),
            details=[] if timestamp else [UNKNOWN_TIME],
        )

    async def fetch(self, ctx: Context, ids: list[str]) -> list[FetchItem]:
        repo = self._repo(ctx)
        api = self._api(ctx)
        semaphore = asyncio.Semaphore(10)

        async def fetch_one(
            sha: str,
        ) -> tuple[str, tuple[datetime | None, str, str]] | FetchItem:
            async with semaphore:
                try:
                    data = await api.get_commit(repo, sha)
                    detail = self._detail(data)
                except PluginError as exc:
                    if exc.error.code == "not_found":
                        return Gone(id=sha)
                    return FetchError(id=sha, error=exc.error)
                return sha, detail

        fetched = list(await asyncio.gather(*(fetch_one(sha) for sha in ids)))
        commits = [item for item in fetched if isinstance(item, tuple)]
        aggregate = (
            Fetched(
                id=commits[0][0],
                covers=[sha for sha, _detail in commits],
                message=self._message(repo, commits),
            )
            if commits
            else None
        )

        results: list[FetchItem] = []
        aggregate_added = False
        for item in fetched:
            if isinstance(item, tuple):
                if not aggregate_added and aggregate is not None:
                    results.append(aggregate)
                    aggregate_added = True
            else:
                results.append(item)
        return results


app = create_app(GithubGetter())
