from typing import Annotated

from pydantic import BaseModel, Field

from .i18n import extra

Credential = Annotated[str, Field(json_schema_extra={"writeOnly": True})]


class AdapterConfig(BaseModel):
    """Plugin-level GitHub token aliases; values are secrets."""

    auth: dict[str, Credential] = Field(
        default_factory=lambda: {"default": ""},
        description="GitHub API tokens keyed by alias.",
        json_schema_extra=extra("plugin.auth"),
    )


class InstanceConfig(BaseModel):
    """Repository and token alias for a monitored instance."""

    repo: str = Field(
        default="",
        description="Repository path, e.g. owner/repo",
        json_schema_extra=extra("instance.repo"),
    )
    commit: bool = Field(
        default=True,
        description="Enable commit monitoring",
        json_schema_extra=extra("instance.commit"),
    )
    auth: str = Field(
        default="default",
        description="Token alias from plugin config",
        json_schema_extra=extra("instance.auth"),
    )
