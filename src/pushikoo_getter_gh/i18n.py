"""Configuration form translations."""

DATA = {
    "plugin.auth": {
        "zh": {
            "title": "GitHub 访问令牌",
            "description": "给每个 GitHub API 访问令牌起一个别名，实例里填别名来选用；令牌为空或别名不存在时匿名访问。",
        },
        "en": {
            "title": "GitHub access tokens",
            "description": "Give each GitHub API token an alias and enter that alias "
            "in the instance to use it; empty tokens or missing aliases "
            "use anonymous access.",
        },
        "ja": {
            "title": "GitHub アクセストークン",
            "description": "GitHub API "
            "のアクセストークンごとに別名を付け、インスタンスにその別名を入力して使います。トークンが空または別名がない場合は匿名アクセスになります。",
        },
    },
    "instance.repo": {
        "zh": {
            "title": "仓库",
            "description": "填写要监控的 GitHub 仓库，格式 `owner/repo`（如 "
            "`owner/example`）；留空无法抓取。",
        },
        "en": {
            "title": "Repository",
            "description": "GitHub repository to monitor in `owner/repo` form (for "
            "example `owner/example`). Required; nothing can be "
            "fetched without it.",
        },
        "ja": {
            "title": "リポジトリ",
            "description": "監視する GitHub リポジトリを `owner/repo` "
            "形式（例：`owner/example`）で入力します。空欄ではコミットを取得できません。",
        },
    },
    "instance.commit": {
        "zh": {
            "title": "监控提交",
            "description": "开启时从仓库最新提交列表发现新提交，关闭时不再产生新条目；默认开启。",
        },
        "en": {
            "title": "Monitor commits",
            "description": "Discovers new commits from the repository commit list "
            "when enabled, and produces no new items when disabled. "
            "Enabled by default.",
        },
        "ja": {
            "title": "コミットを監視",
            "description": "有効にするとリポジトリのコミット一覧から新しいコミットを検出し、無効にすると新しい項目を作成しません。既定は有効です。",
        },
    },
    "instance.auth": {
        "zh": {
            "title": "令牌别名",
            "description": "填写插件配置里的令牌别名，默认 `default`；别名不存在或令牌为空时匿名访问。",
        },
        "en": {
            "title": "Token alias",
            "description": "Enter the token alias from the plugin config; defaults "
            "to `default`. Missing aliases or empty tokens use "
            "anonymous access.",
        },
        "ja": {
            "title": "トークン別名",
            "description": "プラグイン設定のトークン別名を入力します。既定は `default` "
            "です。別名がない場合やトークンが空の場合は匿名アクセスになります。",
        },
    },
}


def extra(path: str) -> dict:
    return {"x-i18n": DATA[path]}
