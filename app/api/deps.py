from typing import Generator, Optional
from fastapi import Depends, HTTPException, status, Header
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from pydantic import ValidationError
from app.core.config import settings
from app.schemas.token import TokenPayload
from app.schemas.user import UserInDB
from app.db.mongodb import db
from bson import ObjectId

reusable_oauth2 = OAuth2PasswordBearer(
    tokenUrl=f"{settings.API_V1_STR}/auth/login"
)

async def get_current_user(
    token: str = Depends(reusable_oauth2)
) -> UserInDB:
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
        )
        token_data = TokenPayload(**payload)
    except (JWTError, ValidationError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Could not validate credentials",
        )
    user_doc = await db.db.users.find_one({"_id": ObjectId(token_data.sub)})
    if not user_doc:
        raise HTTPException(status_code=404, detail="User not found")
    if "_id" in user_doc:
        user_doc["_id"] = str(user_doc["_id"])
    return UserInDB(**user_doc)

async def get_current_active_user(
    current_user: UserInDB = Depends(get_current_user),
) -> UserInDB:
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user

async def get_optional_current_user(
    authorization: Optional[str] = Header(None)
) -> Optional[UserInDB]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        return None
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
        )
        token_data = TokenPayload(**payload)
        user_doc = await db.db.users.find_one({"_id": ObjectId(token_data.sub)})
        if not user_doc:
            return None
        if "_id" in user_doc:
            user_doc["_id"] = str(user_doc["_id"])
        user = UserInDB(**user_doc)
        return user if user.is_active else None
    except Exception:
        return None


def _resolve_member_service_level(member: dict, service: str) -> str:
    role = member.get("role", "Viewer")
    if role == "Owner":
        return "write"
    perms = member.get("service_permissions")
    if isinstance(perms, dict) and len(perms) > 0:
        return perms.get(service, "none")
    return "write" if role in ("Admin", "Editor", "Contributor") else "read"


async def require_service_permission(
    workspace_id: str,
    user_id: str,
    service: str,
    required: str = "read",
) -> dict:
    member = await db.db.members.find_one({
        "workspace_id": workspace_id,
        "user_id": user_id,
    })
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not a member of this workspace",
        )

    level = _resolve_member_service_level(member, service)
    if required == "read":
        if level not in ("read", "write"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You do not have permission to access {service}.",
            )
    elif required == "write":
        if level != "write":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You need write permission for {service} to perform this action.",
            )
    return member


async def require_any_service_permission(
    workspace_id: str,
    user_id: str,
    checks: list[tuple[str, str]],
) -> dict:
    member = await db.db.members.find_one({
        "workspace_id": workspace_id,
        "user_id": user_id,
    })
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not a member of this workspace",
        )

    for service, required in checks:
        level = _resolve_member_service_level(member, service)
        if required == "read" and level in ("read", "write"):
            return member
        if required == "write" and level == "write":
            return member

    services_list = ", ".join(s for s, _ in checks)
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"You do not have permission to access {services_list}.",
    )
