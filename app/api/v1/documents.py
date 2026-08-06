from fastapi import APIRouter, Depends, HTTPException, status, Response, Header
from typing import Any, List,Optional
from app.api.deps import get_current_active_user
from app.schemas.user import UserInDB
from app.schemas.document import DocumentCreate, DocumentUpdate, Document
from app.db.mongodb import db
from bson import ObjectId
import datetime

router = APIRouter()

@router.post("/", response_model=Document)
async def create_document(
    *,
    doc_in: DocumentCreate,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    # Verify member status in workspace
    member = await db.db.members.find_one({
        "workspace_id": doc_in.workspace_id,
        "user_id": current_user.id
    })
    if not member:
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    new_doc = doc_in.dict()
    new_doc["created_by"] = current_user.id
    new_doc["created_at"] = datetime.datetime.utcnow()
    new_doc["updated_at"] = datetime.datetime.utcnow()

    res = await db.db.documents.insert_one(new_doc)
    created = await db.db.documents.find_one({"_id": res.inserted_id})
    if created:
        created["_id"] = str(created["_id"])
    return Document(**created)

@router.get("/workspace/{workspace_id}", response_model=List[Document])
async def list_workspace_documents(
    workspace_id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    member = await db.db.members.find_one({
        "workspace_id": workspace_id,
        "user_id": current_user.id
    })
    if not member:
        raise HTTPException(status_code=403, detail="Not a member of this workspace")

    cursor = db.db.documents.find({"workspace_id": workspace_id}).sort("updated_at", -1)
    items = await cursor.to_list(length=100)
    for it in items:
        if "_id" in it:
            it["_id"] = str(it["_id"])
    return [Document(**it) for it in items]

@router.get("/{id}", response_model=Document)
async def get_document_details(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    try:
        doc = await db.db.documents.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Document ID")
        
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    # Verify membership
    member = await db.db.members.find_one({
        "workspace_id": doc["workspace_id"],
        "user_id": current_user.id
    })
    if not member:
        raise HTTPException(status_code=403, detail="Not authorized to view this document")

    if "_id" in doc:
        doc["_id"] = str(doc["_id"])
    return Document(**doc)

@router.put("/{id}", response_model=Document)
async def update_document(
    id: str,
    doc_in: DocumentUpdate,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    try:
        doc = await db.db.documents.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Document ID")

    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    member = await db.db.members.find_one({
        "workspace_id": doc["workspace_id"],
        "user_id": current_user.id
    })
    if not member:
        raise HTTPException(status_code=403, detail="Not authorized to edit this document")

    update_data = doc_in.dict(exclude_unset=True)
    update_data["updated_at"] = datetime.datetime.utcnow()

    # Detect newly added comments and send notifications + handle @mentions
    old_comments = doc.get("comments", []) or []
    new_comments = update_data.get("comments", []) or []
    if len(new_comments) > len(old_comments):
        added_comment = new_comments[-1]
        sender_name = getattr(current_user, "name", None) or getattr(current_user, "full_name", None) or (current_user.email.split("@")[0] if current_user.email else "User")
        doc_title = doc.get("title", "Untitled Document")
        comment_text = added_comment.get("text", "")
        snippet = comment_text[:60] + "..." if len(comment_text) > 60 else comment_text

        from app.core.notifications_helper import create_and_broadcast_notification, parse_and_notify_mentions
        await create_and_broadcast_notification(
            workspace_id=doc["workspace_id"],
            title=f"New Comment on '{doc_title}'",
            message=f"{sender_name} commented: \"{snippet}\"",
            type="comment",
            sender_name=sender_name,
            user_id=current_user.id,
            link=f"/documents?docId={id}"
        )
        await parse_and_notify_mentions(
            workspace_id=doc["workspace_id"],
            text=comment_text,
            sender_name=sender_name,
            sender_user_id=current_user.id,
            context_title=doc_title,
            link=f"/documents?docId={id}"
        )

    await db.db.documents.update_one({"_id": ObjectId(id)}, {"$set": update_data})
    updated = await db.db.documents.find_one({"_id": ObjectId(id)})
    if updated:
        updated["_id"] = str(updated["_id"])
    return Document(**updated)

@router.delete("/{id}")
async def delete_document(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    try:
        doc = await db.db.documents.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Document ID")

    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    member = await db.db.members.find_one({
        "workspace_id": doc["workspace_id"],
        "user_id": current_user.id
    })
    if not member:
        raise HTTPException(status_code=403, detail="Not authorized to delete this document")

    await db.db.documents.delete_one({"_id": ObjectId(id)})
    # Delete all attachments (assets) uploaded for this document
    await db.db.attachments.delete_many({"field_id": id})
    return {"status": "success", "message": "Document deleted successfully"}

@router.post("/{id}/notify")
async def notify_document_update(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    try:
        doc = await db.db.documents.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Document ID")

    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    workspace_id = doc["workspace_id"]
    member = await db.db.members.find_one({
        "workspace_id": workspace_id,
        "user_id": current_user.id
    })
    if not member:
        raise HTTPException(status_code=403, detail="Not authorized")

    sender_name = getattr(current_user, "name", None) or getattr(current_user, "full_name", None) or (current_user.email.split("@")[0] if current_user.email else "User")
    doc_title = doc.get("title", "Untitled Document")

    # Insert notification document into DB
    notif_doc = {
        "workspace_id": workspace_id,
        "title": f"Document Updated: {doc_title}",
        "message": f"{sender_name} updated and broadcast changes to '{doc_title}'.",
        "type": "document_update",
        "link": f"/documents?docId={id}",
        "sender_name": sender_name,
        "user_id": current_user.id,
        "read": False,
        "created_at": datetime.datetime.utcnow()
    }
    res = await db.db.notifications.insert_one(notif_doc)
    created_notif = await db.db.notifications.find_one({"_id": res.inserted_id})
    created_notif["_id"] = str(created_notif["_id"])
    created_notif["created_at"] = created_notif["created_at"].isoformat()

    # Import ws_manager dynamically to prevent circular imports
    from app.core.websockets import ws_manager
    await ws_manager.broadcast_to_workspace(workspace_id, {
        "event": "notification",
        "data": created_notif
    })

    # Fetch count of workspace members
    members_cursor = db.db.members.find({"workspace_id": workspace_id})
    members = await members_cursor.to_list(length=100)
    count = len(members)

    return {
        "status": "success",
        "message": f"Update notification broadcast to {count} workspace members",
        "members_notified": count,
        "notification": created_notif
    }

@router.get("/{id}/download")
async def download_document(
    id: str,
    token: Optional[str] = None,
    authorization: Optional[str] = Header(None)
) -> Any:
    # Resolve user
    user = None
    if authorization and authorization.startswith("Bearer "):
        raw_token = authorization.split(" ")[1]
    else:
        raw_token = token

    if not raw_token:
        raise HTTPException(status_code=401, detail="Authentication required")

    try:
        from jose import jwt
        from app.core.config import settings
        from app.schemas.token import TokenPayload
        payload = jwt.decode(raw_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        token_data = TokenPayload(**payload)
        user_doc = await db.db.users.find_one({"_id": ObjectId(token_data.sub)})
        if user_doc:
            if "_id" in user_doc:
                user_doc["_id"] = str(user_doc["_id"])
            user = UserInDB(**user_doc)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")

    if not user:
        raise HTTPException(status_code=401, detail="Invalid user")

    try:
        doc = await db.db.documents.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Document ID")
        
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    member = await db.db.members.find_one({
        "workspace_id": doc["workspace_id"],
        "user_id": user.id
    })
    if not member:
        raise HTTPException(status_code=403, detail="Not authorized to download this document")

    # Clean HTML tags to text/markdown format or return as-is. We can return HTML as a .html file, or convert/return.
    # HTML is most complete because ProseMirror editor saves HTML content. Let's return as a clean HTML doc, or Markdown text.
    # Let's provide a markdown-like formatting by keeping HTML format which can be rendered directly by any browser!
    title_safe = doc.get("title", "Untitled").replace(" ", "_")
    content = doc.get("content", "")
    
    # Wrap in simple HTML page for full compatibility
    html_content = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>{doc.get("title", "Untitled")}</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; line-height: 1.6; max-width: 800px; margin: 40px auto; padding: 0 20px; color: #333; }}
        h1 {{ border-bottom: 1px solid #eee; padding-bottom: 10px; }}
        img {{ max-width: 100%; height: auto; }}
    </style>
</head>
<body>
    <h1>{doc.get("title", "Untitled")}</h1>
    {content}
</body>
</html>"""

    return Response(
        content=html_content,
        media_type="text/html",
        headers={
            "Content-Disposition": f'attachment; filename="{title_safe}.html"'
        }
    )
