import base64
from typing import Any, Dict, List, Tuple

import structlog

from .settings import get_settings

logger = structlog.get_logger(__name__)


def _get_composio_client() -> Tuple[bool, Any, str]:
    try:
        from composio import Composio
    except ImportError as exc:
        logger.error("composio_sdk_missing", error=str(exc))
        return False, None, "Composio SDK not installed - install project dependencies first"

    api_key = get_settings().composio_api_key.strip()
    if not api_key:
        return False, None, "Composio API key not configured"

    if "test_" in api_key or "not_configured" in api_key or "replace_with_real_" in api_key:
        return False, None, "Invalid or placeholder Composio API key - configure a real key in .env"

    return True, Composio(api_key=api_key), ""


def _response_items(response: Any) -> List[Any]:
    items = getattr(response, "items", None)
    if items is not None:
        return list(items)
    if isinstance(response, list):
        return response
    return []


def _tool_to_dict(tool: Any) -> Dict[str, Any]:
    if isinstance(tool, dict):
        return tool
    if hasattr(tool, "model_dump"):
        dumped = tool.model_dump()
        if isinstance(dumped, dict):
            return dumped
    if hasattr(tool, "__dict__"):
        return {
            key: value
            for key, value in vars(tool).items()
            if not key.startswith("_")
        }
    return {}


def _check_connection_active(composio: Any, user_id: str, connection_id: str) -> bool:
    try:
        connected_accounts = composio.connected_accounts.list(user_ids=[user_id])
        for account in _response_items(connected_accounts):
            if getattr(account, "status", None) == "ACTIVE" and getattr(account, "id", None) == connection_id:
                return True
    except Exception as exc:
        logger.warning("composio_connection_status_check_failed", error=str(exc))
    return False


def _default_custom_oauth_fields() -> List[Dict[str, Any]]:
    return [
        {
            "name": "client_id",
            "displayName": "Client ID",
            "description": "OAuth client ID from the provider",
            "type": "string",
            "required": True,
        },
        {
            "name": "client_secret",
            "displayName": "Client Secret",
            "description": "OAuth client secret from the provider",
            "type": "password",
            "required": True,
        },
    ]


async def initiate_composio_auth(
    auth_id: str,
    user_id: str,
    callback_url: str,
    auth_type: str,
    credentials: Dict[str, Any],
    toolkit_slug: str = "",
    allow_multiple: bool = True,
) -> Tuple[bool, str, str, str, bool]:
    auth_id_str = (auth_id or "").strip()
    if not auth_id_str and auth_type != "custom_oauth":
        return False, "", "", "Auth ID is required and cannot be empty", False

    user_id_str = (user_id or "").strip()
    if not user_id_str:
        return False, "", "", "User ID is required and cannot be empty", False

    callback_url_str = (callback_url or "").strip()
    if not callback_url_str:
        return False, "", "", "Callback URL is required and cannot be empty", False

    if auth_type not in ("oauth", "api_key", "basic", "custom_oauth"):
        return False, "", "", f"Invalid auth_type: {auth_type}. Must be one of: oauth, api_key, basic, custom_oauth", False

    if auth_type == "api_key" and not (credentials.get("api_key") or "").strip():
        return False, "", "", "credentials.api_key is required for auth_type=api_key", False

    if auth_type == "basic" and not credentials:
        return False, "", "", "credentials are required for auth_type=basic", False

    if auth_type == "custom_oauth":
        if not (credentials.get("client_id") or "").strip():
            return False, "", "", "credentials.client_id is required for auth_type=custom_oauth", False
        if not (credentials.get("client_secret") or "").strip():
            return False, "", "", "credentials.client_secret is required for auth_type=custom_oauth", False
        if not (toolkit_slug or "").strip():
            return False, "", "", "toolkit_slug is required for auth_type=custom_oauth", False

    ok, composio, error = _get_composio_client()
    if not ok:
        return False, "", "", error, False

    try:
        if auth_type == "oauth":
            connection = composio.connected_accounts.initiate(
                user_id=user_id_str,
                auth_config_id=auth_id_str,
                callback_url=callback_url_str,
                allow_multiple=allow_multiple,
            )
            return True, connection.redirect_url, connection.id, "", False

        if auth_type == "api_key":
            values = dict(credentials)
            if "api_key" in values and "generic_api_key" not in values:
                values["generic_api_key"] = values.pop("api_key")
            connection = composio.connected_accounts.initiate(
                user_id=user_id_str,
                auth_config_id=auth_id_str,
                allow_multiple=allow_multiple,
                config={
                    "auth_scheme": "API_KEY",
                    "val": values,
                },
            )
            is_connected = _check_connection_active(composio, user_id_str, connection.id)
            return True, callback_url_str, connection.id, "", is_connected

        if auth_type == "basic":
            connection = composio.connected_accounts.initiate(
                user_id=user_id_str,
                auth_config_id=auth_id_str,
                allow_multiple=allow_multiple,
                config={
                    "auth_scheme": "BASIC",
                    "val": credentials,
                },
            )
            is_connected = _check_connection_active(composio, user_id_str, connection.id)
            return True, callback_url_str, connection.id, "", is_connected

        new_config = composio.auth_configs.create(
            toolkit=toolkit_slug.strip(),
            options={
                "type": "use_custom_auth",
                "auth_scheme": "OAUTH2",
                "credentials": {
                    "client_id": credentials["client_id"],
                    "client_secret": credentials["client_secret"],
                },
            },
        )
        connection = composio.connected_accounts.initiate(
            user_id=user_id_str,
            auth_config_id=new_config.id,
            callback_url=callback_url_str,
            allow_multiple=allow_multiple,
        )
        return True, connection.redirect_url, connection.id, "", False
    except Exception as exc:
        logger.error("composio_auth_failed", error=str(exc), user_id=user_id_str, auth_type=auth_type)
        return False, "", "", f"Authentication initiation failed: {exc}", False


async def get_composio_tools(
    toolkit_slug: str,
    user_id: str,
    limit: int | None = None,
) -> Tuple[bool, List[Dict[str, Any]], str, List[Dict[str, Any]]]:
    if not toolkit_slug or not toolkit_slug.strip():
        return False, [], "Toolkit slug is required and cannot be empty", []

    if not user_id or not user_id.strip():
        return False, [], "User ID is required and cannot be empty", []

    ok, composio, error = _get_composio_client()
    if not ok:
        return False, [], error, []

    try:
        tools = composio.tools.get(
            user_id=user_id.strip(),
            toolkits=[toolkit_slug.strip().lower()],
            limit=999,
        )
        normalized_tools = [_tool_to_dict(tool) for tool in tools]
        if limit is not None and limit > 0:
            normalized_tools = normalized_tools[:limit]

        action_tools: List[Dict[str, Any]] = []
        for index, tool in enumerate(normalized_tools, start=1):
            function_info = tool.get("function", {})
            name = function_info.get("name", f"UNKNOWN_TOOL_{index}")
            description = function_info.get("description", "No description available")
            params = function_info.get("parameters", {})
            properties = params.get("properties", {})
            required_params = params.get("required", [])

            action_parameters = []
            for param_name, param_info in properties.items():
                if not isinstance(param_info, dict):
                    continue
                action_param = {
                    "name": param_name,
                    "type": param_info.get("type", "string"),
                    "description": param_info.get("description", ""),
                    "required": param_name in required_params,
                }
                if param_info.get("format"):
                    action_param["format"] = param_info["format"]
                action_parameters.append(action_param)

            action_tools.append(
                {
                    "id": name.lower(),
                    "name": name.replace("_", " ").title(),
                    "description": description,
                    "type": "COMPOSIO",
                    "config": {"tool_name": name, "user_id": user_id.strip()},
                    "parameters": action_parameters,
                }
            )

        auth_fields: List[Dict[str, Any]] = []
        try:
            configs = composio._client.auth_configs.list(
                toolkit_slug=toolkit_slug.strip().lower(),
                limit=1,
            )
            config_items = _response_items(configs)
            if config_items:
                config = composio._client.auth_configs.retrieve(config_items[0].id)
                raw_fields = getattr(config, "expected_input_fields", []) or []
                for field in raw_fields:
                    if isinstance(field, dict):
                        auth_fields.append(
                            {
                                "name": field.get("name", ""),
                                "displayName": field.get("displayName", field.get("name", "")),
                                "description": field.get("description", ""),
                                "type": field.get("type", "string"),
                                "required": field.get("required", True),
                            }
                        )

                if not auth_fields and getattr(config, "auth_scheme", "") == "OAUTH2" and not getattr(config, "is_composio_managed", True):
                    auth_fields = _default_custom_oauth_fields()

            if not config_items:
                all_toolkits = composio.toolkits.list(limit=1000)
                toolkit_info = next(
                    (
                        toolkit
                        for toolkit in _response_items(all_toolkits)
                        if getattr(toolkit, "slug", None) == toolkit_slug.strip().lower()
                    ),
                    None,
                )
                if toolkit_info is not None:
                    schemes = getattr(toolkit_info, "auth_schemes", []) or []
                    is_oauth = any("OAUTH" in str(scheme).upper() for scheme in schemes)
                    is_no_auth = any("NO_AUTH" in str(scheme).upper() for scheme in schemes)
                    if is_oauth and not is_no_auth:
                        auth_fields = _default_custom_oauth_fields()
        except Exception as exc:
            logger.warning("composio_auth_fields_fetch_failed", toolkit_slug=toolkit_slug, error=str(exc))

        return True, action_tools, "", auth_fields
    except Exception as exc:
        logger.error("composio_tools_fetch_failed", toolkit_slug=toolkit_slug, error=str(exc))
        return False, [], f"Tools retrieval failed: {exc}", []


async def remove_composio_auth(
    user_id: str,
    toolkit_slug: str,
    connected_account_id: str | None = None,
) -> Tuple[bool, str, str]:
    ok, composio, error = _get_composio_client()
    if not ok:
        return False, "", error

    try:
        connected_accounts = composio.connected_accounts.list(
            user_ids=[user_id],
            toolkit_slugs=[toolkit_slug.lower()],
        )
        items = _response_items(connected_accounts)
        if not items:
            return False, "", f"No connected account found for toolkit '{toolkit_slug}'"

        if connected_account_id:
            matching = [account for account in items if getattr(account, "id", None) == connected_account_id]
            if not matching:
                return False, "", f"Connected account '{connected_account_id}' not found for toolkit '{toolkit_slug}'"
            composio.connected_accounts.delete(connected_account_id)
            return True, connected_account_id, ""

        deleted_ids = []
        for account in items:
            account_id = getattr(account, "id", "")
            if not account_id:
                continue
            composio.connected_accounts.delete(account_id)
            deleted_ids.append(account_id)
        return True, ",".join(deleted_ids), ""
    except Exception as exc:
        logger.error("composio_remove_auth_failed", user_id=user_id, toolkit_slug=toolkit_slug, error=str(exc))
        return False, "", f"Authentication removal failed: {exc}"


TOOLKIT_PROFILE_ENDPOINTS: Dict[str, Dict[str, str]] = {
    "googlecalendar": {"endpoint": "https://www.googleapis.com/calendar/v3/calendars/primary", "email_field": "id"},
    "googledrive": {"endpoint": "https://www.googleapis.com/drive/v3/about?fields=user", "email_field": "user.emailAddress"},
    "googlesheets": {"endpoint": "https://www.googleapis.com/drive/v3/about?fields=user", "email_field": "user.emailAddress"},
    "googledocs": {"endpoint": "https://www.googleapis.com/drive/v3/about?fields=user", "email_field": "user.emailAddress"},
    "googleslides": {"endpoint": "https://www.googleapis.com/drive/v3/about?fields=user", "email_field": "user.emailAddress"},
    "googlemeet": {"endpoint": "https://www.googleapis.com/calendar/v3/calendars/primary", "email_field": "id"},
    "zoom": {"endpoint": "https://api.zoom.us/v2/users/me", "email_field": "email"},
    "slack": {"endpoint": "https://slack.com/api/auth.test", "email_field": "user"},
    "microsoft_teams": {"endpoint": "https://graph.microsoft.com/v1.0/me", "email_field": "mail"},
    "outlook": {"endpoint": "https://graph.microsoft.com/v1.0/me", "email_field": "mail"},
    "github": {"endpoint": "https://api.github.com/user", "email_field": "email"},
    "notion": {"endpoint": "https://api.notion.com/v1/users/me", "email_field": "person.email"},
    "trello": {"endpoint": "https://api.trello.com/1/members/me", "email_field": "email"},
    "jira": {"endpoint": "https://api.atlassian.com/me", "email_field": "email"},
    "clickup": {"endpoint": "https://api.clickup.com/api/v2/user", "email_field": "user.email"},
    "salesforce": {"endpoint": "https://login.salesforce.com/services/oauth2/userinfo", "email_field": "email"},
    "intercom": {"endpoint": "https://api.intercom.io/me", "email_field": "email"},
    "zendesk": {"endpoint": "https://api.zendesk.com/api/v2/users/me.json", "email_field": "user.email"},
    "dropbox": {"endpoint": "https://api.dropboxapi.com/2/users/get_current_account", "email_field": "email"},
}


def _get_nested_field(data: Dict[str, Any], field_path: str) -> str | None:
    current: Any = data
    for part in field_path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current if isinstance(current, str) else None


def _fetch_email_via_proxy(
    composio_client: Any,
    connected_account_id: str,
    toolkit_slug: str,
) -> str | None:
    config = TOOLKIT_PROFILE_ENDPOINTS.get(toolkit_slug)
    if not config:
        return None

    try:
        response = composio_client.tools.proxy(
            endpoint=config["endpoint"],
            method="GET",
            connected_account_id=connected_account_id,
        )
        response_data = _tool_to_dict(response)
        provider_data = response_data.get("data", {})
        if not isinstance(provider_data, dict):
            provider_data = {}

        email = _get_nested_field(provider_data, config["email_field"])
        if not email:
            email = _get_nested_field(response_data, config["email_field"])
        return email.strip() if isinstance(email, str) and email.strip() else None
    except Exception as exc:
        logger.warning("composio_proxy_email_lookup_failed", toolkit_slug=toolkit_slug, error=str(exc))
        return None


def _extract_composio_account_info(
    account: Any,
    composio_client: Any = None,
    connected_account_id: str | None = None,
) -> Tuple[str | None, str | None]:
    toolkit_slug = getattr(account, "toolkit_slug", None)
    toolkit_obj = getattr(account, "toolkit", None)
    if not toolkit_slug and toolkit_obj is not None:
        toolkit_slug = getattr(toolkit_obj, "slug", None)

    user_email = getattr(account, "label", None)
    state = getattr(account, "state", None)
    if state is not None:
        val = getattr(state, "val", None)
        if val is not None:
            for field in ("email", "user_email", "authed_user", "account_id"):
                value = getattr(val, field, None)
                if isinstance(value, str) and value.strip() and "@" in value:
                    user_email = value.strip()
                    break

            if not user_email:
                id_token = getattr(val, "id_token", None)
                if isinstance(id_token, str) and id_token:
                    try:
                        payload_b64 = id_token.split(".")[1]
                        padding = (-len(payload_b64)) % 4
                        payload = base64.urlsafe_b64decode(payload_b64 + ("=" * padding))
                        import json
                        claims = json.loads(payload)
                        claim_email = claims.get("email")
                        if isinstance(claim_email, str) and claim_email.strip():
                            user_email = claim_email.strip()
                    except Exception:
                        pass

    if not user_email and composio_client and connected_account_id and toolkit_slug:
        user_email = _fetch_email_via_proxy(
            composio_client=composio_client,
            connected_account_id=connected_account_id,
            toolkit_slug=toolkit_slug,
        )

    return toolkit_slug, user_email


async def get_composio_account_details(
    connected_account_id: str,
) -> Tuple[bool, Dict[str, Any], str]:
    ok, composio, error = _get_composio_client()
    if not ok:
        return False, {}, error

    try:
        account = composio.connected_accounts.get(connected_account_id)
        toolkit_slug, user_email = _extract_composio_account_info(
            account,
            composio_client=composio,
            connected_account_id=connected_account_id,
        )
        return True, {
            "id": getattr(account, "id", connected_account_id),
            "status": getattr(account, "status", "UNKNOWN"),
            "label": user_email,
            "toolkit_slug": toolkit_slug,
            "connection_params": {"user_email": user_email} if user_email else None,
            "created_at": str(getattr(account, "created_at", "")),
        }, ""
    except Exception as exc:
        logger.error("composio_account_lookup_failed", connected_account_id=connected_account_id, error=str(exc))
        return False, {}, f"Failed to fetch account details: {exc}"


async def get_composio_accounts_status(
    user_id: str,
    toolkit_slug: str | None = None,
) -> Tuple[bool, List[Dict[str, Any]], str]:
    ok, composio, error = _get_composio_client()
    if not ok:
        return False, [], error

    try:
        list_kwargs: Dict[str, Any] = {"user_ids": [user_id]}
        if toolkit_slug:
            list_kwargs["toolkit_slugs"] = [toolkit_slug.lower()]

        connected_accounts = composio.connected_accounts.list(**list_kwargs)
        accounts = []
        for account in _response_items(connected_accounts):
            account_id = getattr(account, "id", "")
            extracted_toolkit_slug, user_email = _extract_composio_account_info(
                account,
                composio_client=composio,
                connected_account_id=account_id,
            )
            accounts.append(
                {
                    "connected_account_id": account_id,
                    "status": getattr(account, "status", "UNKNOWN"),
                    "label": user_email,
                    "toolkit_slug": extracted_toolkit_slug,
                    "created_at": str(getattr(account, "created_at", "")),
                }
            )

        return True, accounts, ""
    except Exception as exc:
        logger.error("composio_status_lookup_failed", user_id=user_id, toolkit_slug=toolkit_slug, error=str(exc))
        return False, [], f"Failed to fetch account statuses: {exc}"

