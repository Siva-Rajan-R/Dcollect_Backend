from datetime import timedelta
from typing import Any, Optional
import urllib.parse
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.responses import RedirectResponse
from fastapi.security import OAuth2PasswordRequestForm
from app.core.config import settings
from app.core.security import create_access_token, get_password_hash, verify_password
from app.schemas.token import Token
from app.schemas.user import UserCreate, User, UserInDB
from app.schemas.dauth import DAuthCallbackRequest, DAuthUrlResponse
from app.core.dauth import get_dauth_auth_url, process_dauth_login
from app.db.mongodb import db
from app.api.deps import get_current_active_user

router = APIRouter()

from app.core.redis import redis_client
from app.utils.email import send_otp_email
from app.schemas.user import OTPRequest, OTPVerify
import random

@router.post("/request-otp")
async def request_otp(otp_in: OTPRequest) -> Any:
    """
    Request a 6-digit OTP for passwordless login.
    """
    # For development/testing, we use a fixed OTP if the email contains "test"
    # Otherwise, generate a random one.
    if "test" in otp_in.email.lower() or otp_in.email == "siva967763@gmail.com":
        otp_code = "123456"
    else:
        otp_code = f"{random.randint(100000, 999999)}"
    
    # Store in Redis with 5 min expiration
    await redis_client.redis.setex(f"otp:{otp_in.email}", 300, otp_code)
    
    print(f"\n{'='*40}")
    print(f"DEVELOPMENT OTP FOR {otp_in.email}: {otp_code}")
    print(f"{'='*40}\n")
    
    # Mock send email
    send_otp_email(otp_in.email, otp_code)
    
    return {"msg": "OTP sent to your email (check backend terminal)"}

@router.post("/verify-otp", response_model=Token)
async def verify_otp(otp_in: OTPVerify) -> Any:
    """
    Verify OTP and return access token. If user doesn't exist, create one.
    """
    stored_otp = await redis_client.redis.get(f"otp:{otp_in.email}")
    if not stored_otp or stored_otp != otp_in.otp:
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")
    
    # Delete OTP after successful use
    await redis_client.redis.delete(f"otp:{otp_in.email}")

    user_doc = await db.db.users.find_one({"email": otp_in.email})
    if not user_doc:
        # Create new user on the fly
        new_user = UserInDB(email=otp_in.email)
        result = await db.db.users.insert_one(new_user.dict(by_alias=True, exclude={"id"}))
        user_doc = await db.db.users.find_one({"_id": result.inserted_id})
    
    # Ensure user has at least one workspace
    user_id_str = str(user_doc["_id"])
    member_ws = await db.db.members.find_one({"user_id": user_id_str})
    if not member_ws:
        from datetime import datetime
        from app.schemas.member import Role
        # Create default workspace
        ws_insert = await db.db.workspaces.insert_one({
            "name": "My Workspace",
            "logo_url": None,
            "settings": {},
            "owner_id": user_id_str,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow()
        })
        # Add owner as a member
        await db.db.members.insert_one({
            "user_id": user_id_str,
            "workspace_id": str(ws_insert.inserted_id),
            "role": Role.OWNER,
            "joined_at": datetime.utcnow()
        })
    
    if "_id" in user_doc:
        user_doc["_id"] = str(user_doc["_id"])
    user = UserInDB(**user_doc)
    
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return {
        "access_token": create_access_token(
            user.id, expires_delta=access_token_expires
        ),
        "token_type": "bearer",
    }

@router.post("/me", response_model=User)
async def read_current_user(
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    """
    Get current user.
    """
    return User(**current_user.dict(by_alias=True))

@router.get("/dauth/url", response_model=DAuthUrlResponse)
async def get_dauth_url(flow_type: str = "signin") -> Any:
    """
    Get the DAuth authorization URL from Debuggers DAuth service.
    """
    url = await get_dauth_auth_url(flow_type=flow_type)
    return {"url": url}

@router.post("/dauth/callback", response_model=Token)
@router.post("/dauth/login", response_model=Token)
@router.post("/callback", response_model=Token)
async def dauth_callback_post(data: DAuthCallbackRequest) -> Any:
    """
    Exchange DAuth token_id for application JWT token (SPA frontend flow).
    """
    token_identifier = data.token_id or data.code
    if not token_identifier:
        raise HTTPException(status_code=400, detail="Missing token_id or authorization code")
    result = await process_dauth_login(token_id=token_identifier)
    return result

@router.get("/dauth/callback")
@router.get("/callback")
async def dauth_callback_get(
    token_id: Optional[str] = None,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    error_description: Optional[str] = None
) -> Any:
    """
    Direct callback redirect handler from DAuth (Server-side redirect flow).
    """
    frontend_base = settings.FRONTEND_URL.rstrip("/")
    if error:
        err_msg = error_description or error
        return RedirectResponse(url=f"{frontend_base}/login?error={urllib.parse.quote(err_msg)}")
        
    token_identifier = token_id or code
    if not token_identifier:
        return RedirectResponse(url=f"{frontend_base}/login?error=Missing+token_id")
        
    try:
        result = await process_dauth_login(token_id=token_identifier)
        token = result["access_token"]
        return RedirectResponse(url=f"{frontend_base}/auth/callback?token={token}")
    except Exception as e:
        return RedirectResponse(url=f"{frontend_base}/login?error={urllib.parse.quote(str(e))}")

@router.post("/dauth/verify-signin")
@router.post("/verify-signin")
async def dauth_verify_signin(request: Request) -> Any:
    """
    Verification webhook called by DAuth portal on user sign-in submission.
    Returns 200 to approve credential submission.
    """
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    return {"status": "success", "message": "Verification approved", "data": payload}

