import httpx
import pytest
from pushikoo_sdk import PluginError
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
        assert message["title"] == "GitHub repository owner/repo has a new commit"
        assert message["body"] == r"Fix \*literal\* text" + "\n\nRefs \\#12"
        assert message["urls"] == [f"https://github.com/owner/repo/commit/{SHA}"]
        assert message["author"] == {"id": "ada", "name": "Ada Lovelace"}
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
async def test_list_disabled_and_config_error(monkeypatch):
    monkeypatch.setattr(GithubGetter, "_api", lambda self, ctx: StubAPI())
    async with plugin_client(GithubGetter()) as test:
        disabled = await test.call(
            "/getter/list",
            context={"instance_config": {"repo": "owner/repo", "commit": False}},
        )
        invalid = await test.call("/getter/list")
    assert disabled.status_code == 200
    assert disabled.json() == []
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "invalid_config"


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
