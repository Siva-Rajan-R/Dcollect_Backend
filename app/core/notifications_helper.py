import re
import datetime
from typing import Optional, List, Dict, Any
from bson import ObjectId
from app.db.mongodb import db
from app.core.websockets import ws_manager

async def create_and_broadcast_notification(
    workspace_id: str,
    title: str,
    message: str,
    type: str,  # "document_update", "comment", "mention", "task_update", "task_assigned", "role_change", "permission_change"
    sender_name: str,
    user_id: str,
    link: Optional[str] = None,
    target_user_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Creates a notification record in MongoDB and broadcasts it in real-time via WebSockets.
    """
    notif_doc = {
        "workspace_id": workspace_id,
        "title": title,
        "message": message,
        "type": type,
        "link": link,
        "sender_name": sender_name,
        "user_id": user_id,
        "target_user_id": target_user_id,
        "read": False,
        "created_at": datetime.datetime.utcnow()
    }
    res = await db.db.notifications.insert_one(notif_doc)
    created = await db.db.notifications.find_one({"_id": res.inserted_id})
    if created:
        created["_id"] = str(created["_id"])
        created["created_at"] = created["created_at"].isoformat()

        # Broadcast via WebSockets
        await ws_manager.broadcast_to_workspace(workspace_id, {
            "event": "notification",
            "data": created
        })
    return created or {}

async def parse_and_notify_mentions(
    workspace_id: str,
    text: str,
    sender_name: str,
    sender_user_id: str,
    context_title: str,
    link: str
):
    """
    Scans text for @mentions (e.g. @name, @email), matches workspace members,
    and sends targeted real-time notifications to mentioned users.
    """
    if not text or "@" not in text:
        return

    # Extract all @mention candidates
    matches = re.findall(r'@([a-zA-Z0-9._%+-]+(?:@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})?)', text)
    if not matches:
        return

    # Fetch all members of this workspace
    members_cursor = db.db.members.find({"workspace_id": workspace_id})
    members = await members_cursor.to_list(length=200)

    notified_user_ids = set()

    for m in members:
        u_id = str(m["user_id"])
        if u_id == str(sender_user_id) or u_id in notified_user_ids:
            continue

        # Look up user details
        user_doc = None
        if ObjectId.is_valid(u_id):
            user_doc = await db.db.users.find_one({"_id": ObjectId(u_id)})
        if not user_doc:
            user_doc = await db.db.users.find_one({"_id": u_id})

        if not user_doc:
            continue

        email = user_doc.get("email", "").lower()
        full_name = (user_doc.get("full_name") or user_doc.get("name") or "").lower()
        handle = email.split("@")[0] if email else ""

        # Check if any match matches user's email, full name, or email prefix handle
        is_mentioned = False
        for match in matches:
            m_lower = match.lower()
            if m_lower and (m_lower == handle or m_lower in email or m_lower in full_name.replace(" ", "")):
                is_mentioned = True
                break

        if is_mentioned:
            notified_user_ids.add(u_id)
            snippet = text[:70] + "..." if len(text) > 70 else text
            await create_and_broadcast_notification(
                workspace_id=workspace_id,
                title=f"You were mentioned by {sender_name}",
                message=f"{sender_name} mentioned you in '{context_title}': \"{snippet}\"",
                type="mention",
                sender_name=sender_name,
                user_id=sender_user_id,
                target_user_id=u_id,
                link=link
            )
