"""Deliver workspace invitation emails through DAuth."""

import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


async def send_invitation_email(
    to_email: str,
    inviter_name: str,
    workspace_name: str,
    accept_url: str,
) -> tuple[bool, str | None]:
    secret = settings.resolved_dauth_secret
    if not secret.startswith("dauth_sk_"):
        logger.warning("Workspace invitation email skipped because the DAuth delivery key is missing")
        return False, "DCollect invitation email is unavailable."

    dauth_base = settings.DAUTH_API_URL.strip().rstrip("/")
    payload = {
        "to": to_email,
        "template_name": settings.DAUTH_INVITATION_TEMPLATE_NAME,
        "variables": {
            "inviter_name": inviter_name,
            "workspace_name": workspace_name,
            "accept_url": accept_url,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                f"{dauth_base}/email/send",
                json=payload,
                headers={"Authorization": f"Bearer {secret}"},
            )
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        logger.warning("DAuth workspace invitation request failed (%s)", type(exc).__name__)
    else:
        if response.status_code in (200, 202):
            return True, None
        logger.warning("DAuth workspace invitation request returned HTTP %s", response.status_code)

    return False, "DAuth could not deliver the invitation."
