# pushikoo-getter-gh

Pushikoo HTTP 架构的 GitHub commit getter。插件名与包名一致：`pushikoo-getter-gh`。

## 配置

插件级配置保留旧结构：

| 字段 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `auth` | `dict[str, str]` | `{"default": ""}` | token 别名到 GitHub token 的映射；值是 write-only 密钥 |

实例级配置也保持旧字段名与默认值：

| 字段 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `repo` | `str` | `""` | GitHub 仓库，格式为 `owner/repo` |
| `commit` | `bool` | `true` | 是否列出 commit |
| `auth` | `str` | `"default"` | 从插件级 `auth` 选择 token 别名；不存在或为空时使用匿名 API |

例如，实例 `ArknightsGameData` 可继续使用 `repo`、`commit`、`auth`，插件级 token 仍配置在 `auth` 字典中。Schema 不要求迁移旧键名。

## 镜像与运行

- GHCR：[`ghcr.io/pushikoo/pushikoo-getter-gh:rewrite`](https://ghcr.io/pushikoo/pushikoo-getter-gh:rewrite)
- 容器基于 `ghcr.io/pushikoo/plugin-base:py3.12`，服务监听 `8000`。
- 需要注入 `PUSHIKOO_URL`、`PUSHIKOO_PLUGIN_URL`、`PUSHIKOO_JOIN_SECRET`。
- 插件不保存持久状态，不需要挂载数据卷。

本地启动示例：

```sh
uv sync --locked
PUSHIKOO_URL=http://127.0.0.1:8000 \
PUSHIKOO_PLUGIN_URL=http://127.0.0.1:8001 \
PUSHIKOO_JOIN_SECRET=local-secret \
uv run uvicorn pushikoo_getter_gh.main:app --host 0.0.0.0 --port 8001
```

所有 GitHub 请求均设置独立连接和读取超时，并使用调用上下文提供的 HTTPS/HTTP 代理。`fetch` 不依赖 `list` 缓存，直接按 commit SHA 调 GitHub API。删除的 commit 返回 `gone`；网络超时、带 rate-limit 头的限流响应及 5xx 返回可重试错误。同一次 `fetch` 成功取得的 commit 会按传入顺序合并为一条消息：第一个 SHA 是主 ID，`covers` 包含全部成功 SHA，正文和原文链接逐条连接，作者和时间取最后一条 commit。标题固定为旧版的 `Github仓库{repo}产生了新的提交`，commit 正文按 Markdown 原文转义。

## 开发验证

```sh
uv run --locked pytest -q
uv run --locked ruff check
uv run --locked ruff format --check
```
