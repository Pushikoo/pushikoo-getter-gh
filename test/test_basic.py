import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from pushikoo_sdk import Message, PluginError
from pushikoo_sdk.markdown import Image, Text, escape, split_images, to_text
from pushikoo_sdk.testing import plugin_client

from pushikoo_getter_gh.api import GitHubAPIClient
from pushikoo_getter_gh.config import InstanceConfig
from pushikoo_getter_gh.main import GithubGetter

SHA = "0123456789abcdef0123456789abcdef01234567"
COMMIT = {
    "sha": SHA,
    "commit": {
        "message": "Fix *literal* text\n\nRefs #12",
        "author": {"name": "Ada Lovelace", "date": "2026-12-20T10:30:00Z"},
        "committer": {"date": "2026-12-20T10:31:00Z"},
    },
    "author": {"login": "ada"},
}
GOLDEN = json.loads(
    (Path(__file__).parent / "fixtures" / "github_parity.json").read_text(
        encoding="utf-8"
    )
)


class StubAPI:
    def __init__(self, token=None, proxy=None):
        self.token = token
        self.proxy = proxy

    async def get_commits(self, repo, *, per_page=30):
        assert repo == "owner/repo"
        assert per_page == 30
        return [COMMIT]

    async def get_commit(self, repo, sha):
        assert repo == "owner/repo"
        if sha == "gone":
            raise PluginError("not_found", "not found")
        if sha == "retry":
            raise PluginError("upstream_timeout", "timed out", retryable=True)
        if sha == "bad":
            raise PluginError("upstream_forbidden", "forbidden")
        return {**COMMIT, "sha": sha}


@pytest.mark.asyncio
async def test_cold_fetch_list_message_and_context(monkeypatch):
    clients = []

    def make_api(self, ctx):
        api = StubAPI(
            ctx.config.auth.get(ctx.instance_config.auth, ""),
            ctx.proxy.get("https") if ctx.proxy else None,
        )
        clients.append(api)
        return api

    monkeypatch.setattr(GithubGetter, "_api", make_api)
    async with plugin_client(GithubGetter()) as test:
        response = await test.call(
            "/getter/fetch",
            context={
                "config": {"auth": {"default": "test-token"}},
                "instance_config": {
                    "repo": "owner/repo",
                    "commit": True,
                    "auth": "default",
                },
                "proxy": {"https": "http://proxy.example:8080"},
            },
            ids=[SHA],
        )
        assert response.status_code == 200
        result = response.json()["results"][0]
        assert result["status"] == "message"
        assert result["covers"] == [SHA]
        message = result["message"]
        assert message["source_id"] == SHA
        assert message["title"] == "Github仓库owner/repo产生了新的提交"
        assert message["body"] == escape("Fix *literal* text\n\nRefs #12")
        assert message["urls"] == [f"https://github.com/owner/repo/commit/{SHA}"]
        assert message["author"] == {"id": None, "name": "Ada Lovelace"}
        assert message["ts"] == "2026-12-20T10:31:00Z"
        assert clients[0].token == "test-token"
        assert clients[0].proxy == "http://proxy.example:8080"

        listed = await test.call(
            "/getter/list",
            context={"instance_config": {"repo": "owner/repo", "commit": True}},
        )
        assert listed.status_code == 200
        assert listed.json() == [SHA]


@pytest.mark.asyncio
async def test_fetch_aggregates_in_input_order_and_uses_last_metadata(monkeypatch):
    first = "1111111111111111111111111111111111111111"
    second = "2222222222222222222222222222222222222222"
    responses = {
        first: {
            "sha": first,
            "commit": {
                "message": "First #message",
                "author": {"name": "First Author"},
                "committer": {"date": "2026-12-21T12:00:00Z"},
            },
            "author": {"login": "first-login"},
        },
        second: {
            "sha": second,
            "commit": {
                "message": "Second *message*",
                "author": {"name": "Last Author"},
                "committer": {"date": "2026-12-20T10:31:00Z"},
            },
            "author": {"login": "last-login"},
        },
    }

    class AggregateAPI(StubAPI):
        async def get_commit(self, repo, sha):
            assert repo == "owner/repo"
            return responses[sha]

    monkeypatch.setattr(GithubGetter, "_api", lambda self, ctx: AggregateAPI())
    async with plugin_client(GithubGetter()) as test:
        response = await test.call(
            "/getter/fetch",
            context={"instance_config": {"repo": "owner/repo"}},
            ids=[first, second],
        )

    assert response.status_code == 200
    assert len(response.json()["results"]) == 1
    result = response.json()["results"][0]
    assert result["id"] == first
    assert result["covers"] == [first, second]
    message = result["message"]
    assert message["source_id"] == first
    assert message["body"] == escape("First #message\nSecond *message*")
    assert message["author"] == {"id": None, "name": "Last Author"}
    assert message["ts"] == "2026-12-20T10:31:00Z"
    assert message["urls"] == [
        f"https://github.com/owner/repo/commit/{first}",
        f"https://github.com/owner/repo/commit/{second}",
    ]


@pytest.mark.asyncio
async def test_fetch_keeps_per_id_errors_outside_successful_aggregate(monkeypatch):
    monkeypatch.setattr(GithubGetter, "_api", lambda self, ctx: StubAPI())
    async with plugin_client(GithubGetter()) as test:
        response = await test.call(
            "/getter/fetch",
            context={"instance_config": {"repo": "owner/repo"}},
            ids=[SHA, "gone", "other"],
        )

    results = response.json()["results"]
    assert [item["status"] for item in results] == ["message", "gone"]
    assert results[0]["id"] == SHA
    assert results[0]["covers"] == [SHA, "other"]
    assert results[1] == {"id": "gone", "status": "gone"}


@pytest.mark.asyncio
async def test_fetch_returns_gone_and_per_id_errors(monkeypatch):
    monkeypatch.setattr(GithubGetter, "_api", lambda self, ctx: StubAPI())
    async with plugin_client(GithubGetter()) as test:
        response = await test.call(
            "/getter/fetch",
            context={"instance_config": {"repo": "owner/repo"}},
            ids=["gone", "retry", "bad"],
        )
    assert response.status_code == 200
    results = response.json()["results"]
    assert [item["status"] for item in results] == ["gone", "error", "error"]
    assert results[1]["error"]["retryable"] is True
    assert results[1]["error"]["code"] == "upstream_timeout"
    assert results[2]["error"]["retryable"] is False


@pytest.mark.asyncio
async def test_list_disabled_and_repo_value_is_not_normalized(monkeypatch):
    seen_repos = []

    class RepoAPI(StubAPI):
        async def get_commits(self, repo, *, per_page=30):
            seen_repos.append(repo)
            return []

    monkeypatch.setattr(GithubGetter, "_api", lambda self, ctx: RepoAPI())
    async with plugin_client(GithubGetter()) as test:
        disabled = await test.call(
            "/getter/list",
            context={"instance_config": {"repo": "owner/repo", "commit": False}},
        )
        verbatim = await test.call(
            "/getter/list",
            context={"instance_config": {"repo": " /owner/repo/ "}},
        )
    assert disabled.status_code == 200
    assert disabled.json() == []
    assert verbatim.status_code == 200
    assert verbatim.json() == []
    assert seen_repos == [" /owner/repo/ "]


@pytest.mark.asyncio
async def test_missing_committer_date_uses_fetch_time_without_author_date_fallback(
    monkeypatch, caplog
):
    class MissingFieldsAPI(StubAPI):
        async def get_commit(self, repo, sha):
            return {
                "sha": sha,
                "commit": {
                    "author": {
                        "name": "Legacy Author",
                        "date": "2026-12-20T10:30:00Z",
                    }
                },
            }

    monkeypatch.setattr(GithubGetter, "_api", lambda self, ctx: MissingFieldsAPI())
    before = datetime.now(UTC)
    async with plugin_client(GithubGetter()) as test:
        response = await test.call(
            "/getter/fetch",
            context={"instance_config": {"repo": "owner/repo"}},
            ids=[SHA],
        )
    after = datetime.now(UTC)

    message = response.json()["results"][0]["message"]
    # Within the host's article_max_days window, instead of the 1970 epoch.
    assert before <= datetime.fromisoformat(message["ts"]) <= after
    assert message["details"] == ["发布时间未知"]
    assert message["author"] == {"id": None, "name": "Legacy Author"}
    assert message["body"] == ""
    assert SHA in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("date", ["", None, 1766226660, "2026-12-20 10:31:00"])
async def test_invalid_committer_date_uses_fetch_time(monkeypatch, caplog, date):
    class InvalidDateAPI(StubAPI):
        async def get_commit(self, repo, sha):
            commit = {**COMMIT["commit"], "committer": {"date": date}}
            return {**COMMIT, "sha": sha, "commit": commit}

    monkeypatch.setattr(GithubGetter, "_api", lambda self, ctx: InvalidDateAPI())
    before = datetime.now(UTC)
    async with plugin_client(GithubGetter()) as test:
        response = await test.call(
            "/getter/fetch",
            context={"instance_config": {"repo": "owner/repo"}},
            ids=[SHA],
        )
    after = datetime.now(UTC)

    result = response.json()["results"][0]
    assert result["status"] == "message"
    message = result["message"]
    assert before <= datetime.fromisoformat(message["ts"]) <= after
    assert message["details"] == ["发布时间未知"]
    assert SHA in caplog.text and "literal" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    GOLDEN["cases"],
    ids=[case["old_message_id"] for case in GOLDEN["cases"]],
)
async def test_legacy_golden_messages(case, monkeypatch):
    responses = {item["sha"]: item for item in case["responses"]}

    class GoldenAPI(StubAPI):
        async def get_commit(self, repo, sha):
            assert repo == GOLDEN["repo"]
            return responses[sha]

    monkeypatch.setattr(GithubGetter, "_api", lambda self, ctx: GoldenAPI())
    async with plugin_client(GithubGetter()) as test:
        response = await test.call(
            "/getter/fetch",
            context={"instance_config": {"repo": GOLDEN["repo"]}},
            ids=case["ids"],
        )

    assert response.status_code == 200
    assert len(response.json()["results"]) == 1
    result = response.json()["results"][0]
    legacy = case["legacy"]
    assert result["id"] == case["ids"][0]
    assert result["covers"] == case["ids"]

    payload = result["message"]
    assert payload["source_id"] == case["ids"][0]
    assert payload["title"] == legacy["title"]
    assert payload["author"] == {"id": None, "name": legacy["author"]}
    assert payload["ts"] == legacy["ts"]
    assert payload["details"] == []
    assert payload["urls"] == legacy["urls"]

    parts = split_images(Message.model_validate(payload).body)
    assert all(isinstance(part, Text) for part in parts)
    assert not any(isinstance(part, Image) for part in parts)
    # Markdown keeps every line but drops line-end whitespace and blank-line runs.
    text = "".join(part.text for part in parts if isinstance(part, Text))
    assert text == to_text(escape(legacy["body"]))
    assert [line for line in text.splitlines() if line] == [
        line.strip(" \t") for line in legacy["body"].splitlines() if line.strip(" \t")
    ]


@pytest.mark.asyncio
async def test_http_404_is_gone(monkeypatch):
    async def respond(request):
        return httpx.Response(404, json={"message": "Not Found"})

    api = GitHubAPIClient(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(GithubGetter, "_api", lambda self, ctx: api)
    async with plugin_client(GithubGetter()) as test:
        response = await test.call(
            "/getter/fetch",
            context={"instance_config": {"repo": "owner/repo"}},
            ids=[SHA],
        )
    assert response.status_code == 200
    assert response.json()["results"] == [{"id": SHA, "status": "gone"}]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "headers", "retryable", "code"),
    [
        (403, {"X-RateLimit-Remaining": "59"}, False, "upstream_forbidden"),
        (403, {"X-RateLimit-Remaining": "0"}, True, "upstream_rate_limited"),
        (403, {"Retry-After": "10"}, True, "upstream_rate_limited"),
        (429, {}, True, "upstream_rate_limited"),
        (500, {}, True, "upstream_server_error"),
    ],
)
async def test_http_status_retry_classification(status, headers, retryable, code):
    async def respond(request):
        return httpx.Response(status, headers=headers, json={"message": "mock"})

    api = GitHubAPIClient(transport=httpx.MockTransport(respond))
    with pytest.raises(PluginError) as caught:
        await api.get_commit("owner/repo", SHA)
    assert caught.value.error.retryable is retryable
    assert caught.value.error.code == code


@pytest.mark.asyncio
async def test_timeout_is_retryable():
    async def timeout(request):
        raise httpx.ReadTimeout("mock timeout", request=request)

    api = GitHubAPIClient(transport=httpx.MockTransport(timeout))
    with pytest.raises(PluginError) as caught:
        await api.get_commit("owner/repo", SHA)
    assert caught.value.error.code == "upstream_timeout"
    assert caught.value.error.retryable is True


def test_old_configuration_shapes_and_write_only_schema():
    plugin = GithubGetter()
    assert plugin.instance_config_model is InstanceConfig
    plugin_config = {"auth": {"default": "legacy-token"}}
    instance_config = {
        "repo": "Kengxxiao/ArknightsGameData",
        "commit": True,
        "auth": "default",
    }
    assert (
        plugin.config_model.model_validate(plugin_config).model_dump() == plugin_config
    )
    assert (
        plugin.instance_config_model.model_validate(instance_config).model_dump()
        == instance_config
    )

    manifest = plugin.manifest()
    auth_schema = manifest.config_schema["properties"]["auth"]
    assert auth_schema["additionalProperties"]["writeOnly"] is True
    assert set(manifest.instance_config_schema["properties"]) == {
        "repo",
        "commit",
        "auth",
    }


def test_api_timeout_has_separate_connect_and_read_budgets():
    assert GitHubAPIClient.TIMEOUT.connect == 5
    assert GitHubAPIClient.TIMEOUT.read == 20


@pytest.mark.asyncio
async def test_invalid_upstream_response_retryable_and_not_found_permanent():
    async def respond(request):
        if request.url.path.endswith("/commits/bad"):
            return httpx.Response(200, text="not json")
        return httpx.Response(404, json={"message": "Not Found"})

    api = GitHubAPIClient(transport=httpx.MockTransport(respond))
    with pytest.raises(PluginError) as caught:
        await api.get_commit("owner/repo", "bad")
    assert caught.value.error.code == "upstream_invalid_response"
    assert caught.value.error.retryable is True

    with pytest.raises(PluginError) as caught:
        await api.get_commit("owner/repo", SHA)
    assert caught.value.error.code == "not_found"
    assert caught.value.error.retryable is False

    async def malformed(request):
        return httpx.Response(200, json={"sha": SHA, "commit": "bad"})

    api = GitHubAPIClient(transport=httpx.MockTransport(malformed))
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(GithubGetter, "_api", lambda self, ctx: api)
    try:
        async with plugin_client(GithubGetter()) as test:
            response = await test.call(
                "/getter/fetch",
                context={"instance_config": {"repo": "owner/repo"}},
                ids=[SHA],
            )
    finally:
        monkeypatch.undo()
    item = response.json()["results"][0]
    assert item["error"]["code"] == "upstream_invalid_response"
    assert item["error"]["retryable"] is True
