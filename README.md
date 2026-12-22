# pushikoo-getter-gh

[Pushikoo](https://github.com/Pushikoo/Pushikoo) getter for commits of a GitHub repository.

## Configuration

| Scope | Field | Default | Meaning |
|---|---|---|---|
| Plugin | `auth` | `{"default": ""}` | Map from a name to a GitHub token |
| Instance | `repo` | `""` | `owner/repo` |
| Instance | `commit` | `true` | List commits. If disabled, the instance lists nothing |
| Instance | `auth` | `"default"` | Name of the token. An empty or missing token uses the anonymous API with its lower rate limit |

## Messages

All commits fetched in one call form one message. The body contains the commit messages, followed by a link for each commit. Author and time are those of the last commit in the list. If its commit time is missing or cannot be parsed, the message uses the time of fetching and its metadata reads `发布时间未知` (publication time unknown).

A missing commit returns `gone`. Timeouts, rate limits, HTTP 5xx and malformed responses are retryable.

## Deployment

Add the service to the Compose project of the [Pushikoo](https://github.com/Pushikoo/Pushikoo) host:

```yaml
services:
  github:
    image: ghcr.io/pushikoo/pushikoo-getter-gh:<version>
    restart: unless-stopped
    environment:
      PUSHIKOO_URL: http://pushikoo:8000
      PUSHIKOO_PLUGIN_URL: http://github:8000
      PUSHIKOO_JOIN_SECRET: ${PUSHIKOO_JOIN_SECRET}
```

`PUSHIKOO_JOIN_SECRET` is the registration secret of the host. The plugin registers itself; do not publish its port. The plugin keeps no state and needs no volume.

## Development

```sh
uv sync --locked
uv run ruff check && uv run ruff format --check
uv run pytest -q
docker build -t pushikoo-getter-gh:local .
```

Tests use the SDK's fake host and mocked HTTP responses. CI also runs the [conformance checker](https://github.com/Pushikoo/Pushikoo/blob/main/protocol/README.md#conformance-checker) against the image. A `vX.Y.Z` tag publishes the image and creates a GitHub release.
