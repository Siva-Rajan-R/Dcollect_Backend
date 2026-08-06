import asyncio
import datetime
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, status, Query
from bson import ObjectId
from jose import jwt, JWTError

from app.core.config import settings
from app.core.websockets import ws_manager
from app.api.deps import get_current_active_user
from app.schemas.user import UserInDB
from app.schemas.notification import Notification, NotificationCreate, NotificationInDB
from app.db.mongodb import db

router = APIRouter()

# ── WebSocket Real-time Endpoint ─────────────────────────────────────────────
@router.websocket("/ws/workspace/{workspace_id}")
async def websocket_workspace_endpoint(
    websocket: WebSocket,
    workspace_id: str,
    token: Optional[str] = Query(None)
):
    # Verify token if provided
    user_id = "anonymous"
    if token:
        try:
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
            user_id = payload.get("sub", "anonymous")
        except Exception:
            pass

    await ws_manager.connect(websocket, workspace_id)
    try:
        # Send connection ACK
        await ws_manager.send_personal_message(
            {
                "type": "connected",
                "workspace_id": workspace_id,
                "message": "Connected to real-time notification engine"
            },
            websocket
        )
        while True:
            # Listen for ping / client keep-alive
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, workspace_id)
    except Exception:
        ws_manager.disconnect(websocket, workspace_id)


# ── REST API Endpoints ────────────────────────────────────────────────────────
@router.get("/workspace/{workspace_id}", response_model=List[Notification])
async def list_notifications(
    workspace_id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    # Check membership
    member = await db.db.members.find_one({"workspace_id": workspace_id, "user_id": current_user.id})
    if not member:
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    cursor = db.db.notifications.find({"workspace_id": workspace_id}).sort("created_at", -1).limit(50)
    items = await cursor.to_list(length=50)
    for item in items:
        if "_id" in item:
            item["_id"] = str(item["_id"])
    return [Notification(**item) for item in items]


@router.patch("/{id}/read")
async def mark_notification_read(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    try:
        notif = await db.db.notifications.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid notification ID")

    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found")

    await db.db.notifications.update_one({"_id": ObjectId(id)}, {"$set": {"read": True}})
    return {"status": "success", "message": "Marked as read"}


@router.post("/workspace/{workspace_id}/read-all")
async def mark_all_notifications_read(
    workspace_id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    member = await db.db.members.find_one({"workspace_id": workspace_id, "user_id": current_user.id})
    if not member:
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    await db.db.notifications.update_many({"workspace_id": workspace_id}, {"$set": {"read": True}})
    return {"status": "success", "message": "All notifications marked as read"}


@router.post("/workspace/{workspace_id}/broadcast")
async def broadcast_notification(
    workspace_id: str,
    payload: NotificationCreate,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    member = await db.db.members.find_one({"workspace_id": workspace_id, "user_id": current_user.id})
    if not member:
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    sender_name = getattr(current_user, "name", None) or getattr(current_user, "full_name", None) or (current_user.email.split("@")[0] if current_user.email else "User")
    
    doc = {
        "workspace_id": workspace_id,
        "title": payload.title,
        "message": payload.message,
        "type": payload.type,
        "link": payload.link,
        "sender_name": sender_name,
        "user_id": current_user.id,
        "read": False,
        "created_at": datetime.datetime.utcnow()
    }
    res = await db.db.notifications.insert_one(doc)
    created = await db.db.notifications.find_one({"_id": res.inserted_id})
    created["_id"] = str(created["_id"])
    created["created_at"] = created["created_at"].isoformat()

    # Broadcast real-time WebSocket event to all connected workspace members
    await ws_manager.broadcast_to_workspace(workspace_id, {
        "event": "notification",
        "data": created
    })

    return {"status": "success", "notification": Notification(**created)}
