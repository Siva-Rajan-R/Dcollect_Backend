"""Receive public DCollect contact enquiries."""

import logging
from html import escape
from time import time
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.email_service import send_single_email
from app.core.redis import redis_client

logger = logging.getLogger(__name__)
router = APIRouter()


class ContactEnquiry(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=150)
    phone: str = Field(min_length=1, max_length=40)
    email: EmailStr
    country: str = Field(default="India", min_length=1, max_length=100)
    state: str = Field(default="", max_length=100)
    district: str = Field(min_length=1, max_length=150)
    business_name: str = Field(default="", max_length=150)
    enquiry_type: Literal[
        "Book a Demo", "Workspace & Plans", "General Enquiry", "Account or sign-in issue",
        "Workspace or permissions issue", "Form or document issue", "Automation or integration issue",
        "Subscription or billing issue", "Other issue",
    ] = "Book a Demo"
    message: str = Field(default="", max_length=3000)


@router.post("/enquiry")
async def submit_contact_enquiry(enquiry: ContactEnquiry, request: Request):
    client_secret = (settings.DAUTH_CLIENT_SECRET or "").strip()
    fallback_secret = (settings.DAUTH_CONTACT_CLIENT_SECRET or "").strip()
    dauth_secret = client_secret if client_secret.startswith("dauth_sk_") else (fallback_secret or client_secret)
    has_smtp = bool(settings.SMTP_ENABLED and settings.SMTP_USER and settings.SMTP_PASSWORD)
    use_dauth_email = bool(dauth_secret) and (dauth_secret.startswith("dauth_sk_") or not has_smtp)
    if not ((use_dauth_email or has_smtp) and redis_client.redis):
        raise HTTPException(503, "Enquiries are temporarily unavailable. Please try again or email support.")

    client = request.client.host if request.client else "unknown"
    bucket = int(time()) // 60
    key = f"dcollect:contact:{client}:{bucket}"
    try:
        async with redis_client.redis.pipeline(transaction=True) as transaction:
            transaction.incr(key)
            transaction.expire(key, 120)
            count, _ = await transaction.execute()
    except RedisError:
        raise HTTPException(503, "Enquiries are temporarily unavailable. Please try again or email support.") from None

    if count > 5:
        raise HTTPException(429, "Too many enquiries. Please try again in a minute.", headers={"Retry-After": "60"})

    if use_dauth_email:
        dauth_base = (settings.DAUTH_API_URL or "https://api.dauth.debuggerstechnologies.com").strip().rstrip("/")
        payload = {
            "to": settings.CONTACT_ENQUIRY_EMAIL,
            "template_name": settings.DAUTH_CONTACT_TEMPLATE_NAME,
            "variables": {
                "enquiry_type": f"DCollect - {enquiry.enquiry_type}",
                "name": str(enquiry.name),
                "phone": str(enquiry.phone),
                "email": str(enquiry.email),
                "company": str(enquiry.business_name or "Not specified"),
                "country": str(enquiry.country),
                "state": str(enquiry.state or "Not specified"),
                "city": str(enquiry.district),
                "message": str(enquiry.message or "No message provided"),
            },
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as http_client:
                resp = await http_client.post(
                    f"{dauth_base}/email/send",
                    json=payload,
                    headers={"Authorization": f"Bearer {dauth_secret}", "Content-Type": "application/json"},
                )
            delivered = resp.status_code in (200, 202)
            if not delivered:
                logger.warning("DCollect DAuth contact delivery failed (%s)", resp.status_code)
        except Exception as exc:
            logger.warning("DCollect DAuth contact delivery failed (%s)", type(exc).__name__)
            delivered = False
    else:
        location = ", ".join(part for part in (enquiry.district, enquiry.state, enquiry.country) if part)
        subject = f"New DCollect enquiry: {enquiry.enquiry_type}"
        body = "\n".join((
            f"Name: {enquiry.name}",
            f"Email: {enquiry.email}",
            f"Phone: {enquiry.phone}",
            f"Business: {enquiry.business_name or 'Not specified'}",
            f"Location: {location}",
            "",
            enquiry.message or "No message provided.",
        ))

        password = settings.SMTP_PASSWORD or ""
        if settings.SMTP_HOST.lower().rstrip(".") == "smtp.gmail.com":
            password = "".join(password.split())
        try:
            delivered = await send_single_email(
                config={
                    "provider": "smtp",
                    "from_name": "DCollect",
                    "from_email": settings.SMTP_FROM or settings.SMTP_USER,
                    "reply_to": str(enquiry.email),
                    "smtp_host": settings.SMTP_HOST,
                    "smtp_port": settings.SMTP_PORT,
                    "smtp_user": settings.SMTP_USER,
                    "smtp_password": password,
                    "smtp_security": "ssl" if settings.SMTP_PORT == 465 else "tls",
                },
                to_email=settings.CONTACT_ENQUIRY_EMAIL,
                subject=subject,
                body_content=f'<pre style="white-space: pre-wrap">{escape(body)}</pre>',
            )
        except Exception as exc:
            logger.warning("DCollect contact delivery failed (%s)", type(exc).__name__)
            delivered = False

    if not delivered:
        raise HTTPException(502, "Your enquiry could not be delivered. Please try again or email support.")
    return {"success": True}
