from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class ComposioAuthRequest(BaseModel):
    auth_id: Optional[str] = Field(
        default=None,
        description="Auth config ID from Composio (e.g. ac_8AXSbt0gBkqs). Optional for custom_oauth.",
    )
    user_id: str = Field(..., description="Organization identifier (e.g. 1-z360)")
    callback_url: str = Field(..., description="URL for OAuth redirect callback")
    auth_type: Optional[Literal["oauth", "api_key", "basic", "custom_oauth"]] = Field(
        default=None,
        description="Authentication method. One of: oauth, api_key, basic, custom_oauth",
    )
    credentials: Dict[str, Any] = Field(
        default_factory=dict,
        description="Auth credentials. Shape depends on auth_type.",
    )
    toolkit_slug: Optional[str] = Field(
        default=None,
        description="Toolkit slug (e.g. gmail). Required for custom_oauth.",
    )
    oauth_enabled: Optional[bool] = Field(default=None, deprecated=True)
    api_enabled: Optional[bool] = Field(default=None, deprecated=True)
    user_api_key: Optional[str] = Field(default=None, deprecated=True)
    allow_multiple: Optional[bool] = Field(
        default=True,
        description="Whether Composio should allow multiple connected accounts for the same toolkit.",
    )

    @model_validator(mode="after")
    def resolve_legacy_fields(self) -> "ComposioAuthRequest":
        if self.auth_type is not None:
            return self

        if self.api_enabled:
            self.auth_type = "api_key"
            self.credentials = {"api_key": self.user_api_key or ""}
        else:
            self.auth_type = "oauth"
        return self


class ComposioAuthResponse(BaseModel):
    success: bool = Field(..., description="Whether authentication initiation was successful")
    redirect_url: str = Field(..., description="URL for the user to visit or callback URL for direct auth")
    connection_request_id: str = Field(..., description="Connection request ID for tracking")
    user_id: str = Field(..., description="User identifier")
    message: str = Field(..., description="Response message")
    is_connected: bool = Field(
        default=False,
        description="Whether the account is already connected without user redirection",
    )


class ComposioToolsRequest(BaseModel):
    toolkit_slug: str = Field(..., description="Toolkit identifier (e.g. gmail, github, slack)")
    user_id: str | None = Field(None, description="User identifier for Composio tools")


class ComposioToolsResponse(BaseModel):
    success: bool = Field(..., description="Whether tools retrieval was successful")
    toolkit_slug: str = Field(..., description="Toolkit identifier used")
    tools_count: int = Field(..., description="Number of tools returned")
    tools: List[Dict[str, Any]] = Field(..., description="Array of tools in action map format")
    auth_fields: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Credential fields required to connect the toolkit",
    )
    message: str = Field(..., description="Response message")


class ComposioRemoveAuthRequest(BaseModel):
    user_id: str = Field(..., description="User identifier")
    toolkit_slug: str = Field(..., description="Toolkit slug name (e.g. gmail)")
    connected_account_id: str | None = Field(
        None,
        description="Specific connected account ID to remove. If omitted, all matching accounts are removed.",
    )


class ComposioRemoveAuthResponse(BaseModel):
    success: bool = Field(..., description="Whether authentication removal was successful")
    user_id: str = Field(..., description="User identifier")
    toolkit_slug: str = Field(..., description="Toolkit slug that was removed")
    account_id: str | None = Field(None, description="Account ID or comma-separated IDs that were removed")
    message: str = Field(..., description="Response message")


class ComposioAccountDetailsResponse(BaseModel):
    success: bool = Field(..., description="Whether account details retrieval was successful")
    id: str = Field(..., description="Connected account ID")
    status: str = Field(..., description="Account status (e.g. ACTIVE, PENDING)")
    label: str | None = Field(None, description="Account label (often the email)")
    toolkit_slug: str | None = Field(None, description="Toolkit slug")
    connection_params: Dict[str, Any] | None = Field(
        None,
        description="Connection parameters including user_email when available",
    )
    created_at: str | None = Field(None, description="Account creation timestamp")
    message: str = Field(..., description="Response message")


class ComposioAccountStatus(BaseModel):
    connected_account_id: str = Field(..., description="Composio connected account ID")
    status: str = Field(..., description="Account status (ACTIVE, EXPIRED, FAILED, etc.)")
    label: str | None = Field(None, description="Account label (often the email)")
    toolkit_slug: str | None = Field(None, description="Toolkit slug")
    created_at: str | None = Field(None, description="Account creation timestamp")


class ComposioStatusRequest(BaseModel):
    user_id: str = Field(..., description="User identifier")
    toolkit_slug: str | None = Field(
        None,
        description="Optional toolkit slug to filter. If omitted, returns all toolkits.",
    )


class ComposioStatusResponse(BaseModel):
    success: bool = Field(..., description="Whether status check was successful")
    user_id: str = Field(..., description="User identifier")
    accounts: List[ComposioAccountStatus] = Field(
        ...,
        description="List of connected accounts with their statuses",
    )
    message: str = Field(..., description="Response message")
