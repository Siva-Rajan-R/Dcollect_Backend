import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
import httpx
from jose import jwt
from fastapi import HTTPException, status

from app.core.config import settings
from app.core.security import create_access_token
from app.db.mongodb import db
from app.schemas.user import UserInDB
from app.schemas.member import Role

logger = logging.getLogger(__name__)

async def get_dauth_auth_url(flow_type: str = "signin") -> str:
    """
    Initializes an authentication request with Debuggers DAuth API
    and retrieves the branded hosted login/signup portal URL.
    """
    url = f"{settings.DAUTH_API_URL.rstrip('/')}/auth"
    secret = settings.resolved_dauth_secret
    if secret.startswith("dauth_sk_"):
        payload = {
            "auth_template_id": settings.DAUTH_CLIENT_ID,
            "client_secret": secret,
            "flow_type": flow_type,
        }
    else:
        payload = {
            "apikey": settings.DAUTH_CLIENT_ID,
            "flow_type": flow_type,
        }
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DCollect/1.0"
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            response = await client.post(url, json=payload, headers=headers)
        except Exception as e:
            logger.error(f"Error connecting to DAuth service: {e}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Unable to communicate with DAuth service: {str(e)}"
            )

    if response.status_code != 200:
        logger.error(f"DAuth initialization failed: {response.status_code} - {response.text}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"DAuth initialization failed: {response.text}"
        )

    data = response.json()
    if flow_type == "signup":
        return data.get("signup_url") or data.get("signin_url")
    return data.get("signin_url")


async def exchange_token_id_for_user(token_id: str) -> Dict[str, Any]:
    """
    Exchanges the token_id received from DAuth redirect callback
    along with client_secret to retrieve the authenticated user profile & JWT.
    """
    url = f"{settings.DAUTH_API_URL.rstrip('/')}/auth/authenticated-user"
    secret = settings.resolved_dauth_secret
    if secret.startswith("dauth_sk_"):
        payload = {
            "token_id": token_id,
            "auth_template_id": settings.DAUTH_CLIENT_ID,
            "client_secret": secret,
        }
    else:
        payload = {
            "token_id": token_id,
            "client_id": settings.DAUTH_CLIENT_ID,
            "client_secret": secret,
        }
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DCollect/1.0"
    }

    async with httpx.AsyncClient(timeout=15.0) as client:
        try:
            response = await client.post(url, json=payload, headers=headers)
        except Exception as e:
            logger.error(f"Error exchanging token_id with DAuth: {e}")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to communicate with DAuth server: {str(e)}"
            )

    if response.status_code != 200:
        logger.error(f"DAuth token exchange failed: {response.status_code} - {response.text}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"DAuth authentication failed: {response.text}"
        )

    res_data = response.json()
    # Response may be {"token": "eyJ..."} or direct user dictionary
    raw_jwt = res_data.get("token")
    claims = {}
    if raw_jwt:
        try:
            claims = jwt.get_unverified_claims(raw_jwt)
        except Exception as e:
            logger.warning(f"Could not parse DAuth JWT claims: {e}")

    email = (
        claims.get("email") 
        or claims.get("user_email") 
        or res_data.get("email")
        or res_data.get("user_email")
    )
    name = (
        claims.get("name")
        or claims.get("user_name")
        or claims.get("full_name")
        or res_data.get("name")
        or (email.split("@")[0] if email else None)
    )

    if not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to extract user email from DAuth profile."
        )

    return {
        "email": email.strip().lower(),
        "name": name,
        "raw_claims": {**res_data, **claims}
    }


async def process_dauth_login(token_id: str) -> Dict[str, Any]:
    """
    Exchanges token_id, registers/finds user in MongoDB, provisions workspace,
    and returns a DCollect JWT session token.
    """
    user_info = await exchange_token_id_for_user(token_id)
    email = user_info["email"]
    name = user_info["name"]

    user_doc = await db.db.users.find_one({"email": email})
    if not user_doc:
        new_user = UserInDB(
            email=email,
            name=name,
            full_name=name,
            is_verified=True,
            is_active=True
        )
        result = await db.db.users.insert_one(new_user.dict(by_alias=True, exclude={"id"}))
        user_doc = await db.db.users.find_one({"_id": result.inserted_id})
    else:
        update_fields = {}
        if not user_doc.get("name") and name:
            update_fields["name"] = name
        if not user_doc.get("is_verified"):
            update_fields["is_verified"] = True
        if update_fields:
            await db.db.users.update_one({"_id": user_doc["_id"]}, {"$set": update_fields})
            user_doc = await db.db.users.find_one({"_id": user_doc["_id"]})

    user_id_str = str(user_doc["_id"])

    # Ensure default workspace exists
    member_ws = await db.db.members.find_one({"user_id": user_id_str})
    if not member_ws:
        ws_name = f"{name}'s Workspace" if name else "My Workspace"
        ws_insert = await db.db.workspaces.insert_one({
            "name": ws_name,
            "logo_url": None,
            "settings": {},
            "owner_id": user_id_str,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow()
        })
        await db.db.members.insert_one({
            "user_id": user_id_str,
            "workspace_id": str(ws_insert.inserted_id),
            "role": Role.OWNER,
            "joined_at": datetime.utcnow()
        })

    if not user_doc.get("is_active", True):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Inactive user account")

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    dcollect_token = create_access_token(user_id_str, expires_delta=access_token_expires)

    return {
        "access_token": dcollect_token,
        "token_type": "bearer",
        "user": {
            "id": user_id_str,
            "email": email,
            "name": name,
        }
    }
