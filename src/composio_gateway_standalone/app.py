import logging

import structlog
import uvicorn
from fastapi import FastAPI, HTTPException

from .models import (
    ComposioAccountDetailsResponse,
    ComposioAccountStatus,
    ComposioAuthRequest,
    ComposioAuthResponse,
    ComposioRemoveAuthRequest,
    ComposioRemoveAuthResponse,
    ComposioStatusRequest,
    ComposioStatusResponse,
    ComposioToolsRequest,
    ComposioToolsResponse,
)
from .services import (
    get_composio_account_details,
    get_composio_accounts_status,
    get_composio_tools,
    initiate_composio_auth,
    remove_composio_auth,
)
from .settings import get_settings


def configure_logging(log_level: str) -> None:
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(level=numeric_level, format="%(message)s")
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


settings = get_settings()
configure_logging(settings.log_level)
logger = structlog.get_logger(__name__)

app = FastAPI(
    title=settings.service_name,
    version=settings.service_version,
    description="Standalone Composio gateway endpoints extracted from the main gateway.",
)


@app.get("/")
async def root() -> dict[str, str]:
    return {"message": f"{settings.service_name} is running"}


@app.get("/health")
async def health() -> dict[str, str]:
    return {
        "status": "healthy",
        "service": settings.service_name,
        "version": settings.service_version,
        "environment": settings.app_env,
    }


@app.post("/composio/auth", response_model=ComposioAuthResponse)
async def initiate_composio_authentication(request: ComposioAuthRequest) -> ComposioAuthResponse:
    try:
        if not request.user_id or not request.callback_url:
            raise HTTPException(status_code=400, detail="user_id and callback_url are required")

        if not request.auth_id and request.auth_type != "custom_oauth":
            raise HTTPException(status_code=400, detail="auth_id is required (except for custom_oauth)")

        allow_multiple = True if request.allow_multiple is None else request.allow_multiple
        success, redirect_url, connection_request_id, info_msg, is_connected = await initiate_composio_auth(
            auth_id=request.auth_id,
            user_id=request.user_id,
            callback_url=request.callback_url,
            auth_type=request.auth_type or "oauth",
            credentials=request.credentials,
            toolkit_slug=request.toolkit_slug or "",
            allow_multiple=allow_multiple,
        )

        if not success:
            raise HTTPException(status_code=500, detail=f"Failed to initiate authentication: {info_msg}")

        message_map = {
            "oauth": f"OAuth flow initiated for user {request.user_id}",
            "api_key": f"API Key authentication {'successful' if is_connected else 'initiated'} for user {request.user_id}",
            "basic": f"Basic authentication {'successful' if is_connected else 'initiated'} for user {request.user_id}",
            "custom_oauth": f"Custom OAuth flow initiated for user {request.user_id}",
        }

        return ComposioAuthResponse(
            success=True,
            redirect_url=redirect_url,
            connection_request_id=connection_request_id,
            user_id=request.user_id,
            message=message_map.get(request.auth_type or "oauth", info_msg or "Authentication initiated"),
            is_connected=is_connected,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("composio_auth_endpoint_failed", error=str(exc))
        raise HTTPException(status_code=500, detail=f"Internal server error during authentication: {exc}")


@app.post("/composio/tools", response_model=ComposioToolsResponse)
async def get_composio_toolkit_tools(request: ComposioToolsRequest) -> ComposioToolsResponse:
    try:
        if not request.toolkit_slug or not request.toolkit_slug.strip():
            raise HTTPException(status_code=400, detail="toolkit_slug is required")
        if not request.user_id or not request.user_id.strip():
            raise HTTPException(status_code=400, detail="user_id is required")

        success, tools_list, error_msg, auth_fields = await get_composio_tools(
            toolkit_slug=request.toolkit_slug.strip(),
            user_id=request.user_id.strip(),
        )
        if not success:
            raise HTTPException(status_code=500, detail=f"Failed to retrieve tools: {error_msg}")

        return ComposioToolsResponse(
            success=True,
            toolkit_slug=request.toolkit_slug,
            tools_count=len(tools_list),
            tools=tools_list,
            auth_fields=auth_fields,
            message=f"Retrieved {len(tools_list)} tools for {request.toolkit_slug} toolkit",
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("composio_tools_endpoint_failed", error=str(exc))
        raise HTTPException(status_code=500, detail=f"Internal server error during tools retrieval: {exc}")


@app.post("/composio/remove_auth", response_model=ComposioRemoveAuthResponse)
async def remove_composio_authentication(request: ComposioRemoveAuthRequest) -> ComposioRemoveAuthResponse:
    try:
        if not request.user_id or not request.user_id.strip():
            raise HTTPException(status_code=400, detail="user_id is required")
        if not request.toolkit_slug or not request.toolkit_slug.strip():
            raise HTTPException(status_code=400, detail="toolkit_slug is required")

        success, account_id, error_msg = await remove_composio_auth(
            user_id=request.user_id,
            toolkit_slug=request.toolkit_slug,
            connected_account_id=request.connected_account_id,
        )
        if not success:
            raise HTTPException(status_code=500, detail=f"Failed to remove authentication: {error_msg}")

        message = f"Successfully removed {request.toolkit_slug} authentication for user {request.user_id}"
        if account_id:
            message += f" (Account ID: {account_id})"

        return ComposioRemoveAuthResponse(
            success=True,
            user_id=request.user_id,
            toolkit_slug=request.toolkit_slug,
            account_id=account_id,
            message=message,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("composio_remove_auth_endpoint_failed", error=str(exc))
        raise HTTPException(status_code=500, detail=f"Internal server error during authentication removal: {exc}")


@app.get("/composio/accounts/{account_id}", response_model=ComposioAccountDetailsResponse)
async def get_composio_account(account_id: str) -> ComposioAccountDetailsResponse:
    try:
        if not account_id or not account_id.strip():
            raise HTTPException(status_code=400, detail="account_id is required")

        success, account_data, error_msg = await get_composio_account_details(account_id)
        if not success:
            raise HTTPException(status_code=404, detail=f"Account not found: {error_msg}")

        return ComposioAccountDetailsResponse(
            success=True,
            id=account_data.get("id", account_id),
            status=account_data.get("status", "UNKNOWN"),
            label=account_data.get("label"),
            toolkit_slug=account_data.get("toolkit_slug"),
            connection_params=account_data.get("connection_params"),
            created_at=account_data.get("created_at"),
            message="Account details retrieved successfully",
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("composio_account_details_endpoint_failed", error=str(exc))
        raise HTTPException(status_code=500, detail=f"Internal server error fetching account details: {exc}")


@app.post("/composio/status", response_model=ComposioStatusResponse)
async def check_composio_status(request: ComposioStatusRequest) -> ComposioStatusResponse:
    try:
        if not request.user_id or not request.user_id.strip():
            raise HTTPException(status_code=400, detail="user_id is required")

        success, accounts, error_msg = await get_composio_accounts_status(
            user_id=request.user_id,
            toolkit_slug=request.toolkit_slug,
        )
        if not success:
            raise HTTPException(status_code=500, detail=f"Failed to check account status: {error_msg}")

        return ComposioStatusResponse(
            success=True,
            user_id=request.user_id,
            accounts=[ComposioAccountStatus(**account) for account in accounts],
            message=f"Found {len(accounts)} connected account(s)",
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("composio_status_endpoint_failed", error=str(exc))
        raise HTTPException(status_code=500, detail=f"Internal server error checking account status: {exc}")


def run() -> None:
    runtime_settings = get_settings()
    uvicorn.run(
        "composio_gateway_standalone.app:app",
        host=runtime_settings.host,
        port=runtime_settings.port,
        reload=False,
    )
