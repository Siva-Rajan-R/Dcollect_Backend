import uuid
import io
import re
import zipfile
from typing import Any, List, Optional
from urllib.parse import quote
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Header, Request, Query
from fastapi.responses import RedirectResponse, StreamingResponse, HTMLResponse
from app.api.deps import get_current_active_user, require_service_permission
from app.schemas.attachment import Attachment, AttachmentInDB
from app.schemas.folder import Folder, FolderCreate, FolderUpdate
from app.schemas.user import UserInDB
from app.core.minio import get_minio_client
from app.core.config import settings
from app.db.mongodb import db
from bson import ObjectId
from jose import jwt
from app.schemas.token import TokenPayload
import datetime

router = APIRouter()

BUCKET_NAME = "dcollect-attachments"


async def _has_owner_only_folder(folder: Optional[dict]) -> bool:
    visited = set()
    while folder:
        if folder.get("access_level") == "owner":
            return True
        parent_id = folder.get("parent_folder_id")
        if not parent_id:
            return False
        if not ObjectId.is_valid(parent_id) or parent_id in visited:
            return True
        visited.add(parent_id)
        folder = await db.db.folders.find_one({"_id": ObjectId(parent_id), "workspace_id": folder["workspace_id"]})
    return False


async def _effective_attachment_access(attachment: dict, folder: Optional[dict]) -> str:
    level = attachment.get("access_level", "public")
    folder_level = folder.get("access_level", "members") if folder else None
    if level == "owner" or folder_level == "owner":
        return "owner"
    if level != "public":
        return "members"

    # Workspace asset uploads default to members, so an existing public value was
    # chosen in Assets. Public form uploads used the same value by default.
    uploader = attachment.get("uploaded_by")
    is_workspace_asset = attachment.get("field_id") == "assets" and uploader and uploader != "anonymous"
    explicitly_public = attachment.get("public_link_enabled") is True or is_workspace_asset
    if folder_level == "members":
        if not explicitly_public:
            return "members"
        if await _has_owner_only_folder(folder):
            return "owner"
    return "public"


def _delete_minio_object(minio_path: Optional[str]) -> None:
    """Remove an object from MinIO if a path is present."""
    if not minio_path:
        return
    try:
        minio_client = get_minio_client()
        if minio_client:
            minio_client.remove_object(BUCKET_NAME, minio_path)
    except Exception as e:
        print(f"Failed to delete MinIO object '{minio_path}': {e}")

# Helper function to manually verify JWT token from query string or headers
async def get_user_from_token_or_header(
    authorization: Optional[str] = Header(None),
    token: Optional[str] = None
) -> Optional[UserInDB]:
    raw_token = None
    if authorization and authorization.startswith("Bearer "):
        raw_token = authorization.split(" ")[1]
    elif token:
        raw_token = token
        
    if not raw_token:
        return None
        
    try:
        payload = jwt.decode(
            raw_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
        )
        token_data = TokenPayload(**payload)
        user_doc = await db.db.users.find_one({"_id": ObjectId(token_data.sub)})
        if user_doc:
            if "_id" in user_doc:
                user_doc["_id"] = str(user_doc["_id"])
            return UserInDB(**user_doc)
    except Exception:
        return None
    return None

# Helper to automatically resolve or create folders for forms, cards, documents, etc.
async def get_or_create_auto_folder(
    workspace_id: str,
    item_name: str,
    item_type: str,
    user_id: str
) -> Optional[str]:
    if not workspace_id or not item_name:
        return None
        
    folder_name = item_name.strip()
    # Auto-folders created here are always of type "assets"
    folder_type = "assets"
    
    # Check if folder exists at Root level with same type
    folder = await db.db.folders.find_one({
        "workspace_id": workspace_id,
        "parent_folder_id": None,
        "folder_type": folder_type,
        "name": folder_name
    })
    if folder:
        return str(folder["_id"])
        
    # Create new folder inheriting 'members' access level by default
    new_folder = {
        "workspace_id": workspace_id,
        "name": folder_name,
        "access_level": "members",
        "parent_folder_id": None,
        "folder_type": folder_type,
        "created_by": user_id,
        "created_at": datetime.datetime.utcnow()
    }
    res = await db.db.folders.insert_one(new_folder)
    return str(res.inserted_id)

# ==================== FOLDERS CRUD ====================

@router.post("/folders", response_model=Folder)
async def create_folder(
    folder_in: FolderCreate,
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    # Verify member status and assets write permission in workspace
    await require_service_permission(folder_in.workspace_id, current_user.id, "assets", "write")

    # Enforce unique folder names constraint under same parent folder and same type
    p_id = folder_in.parent_folder_id if folder_in.parent_folder_id and folder_in.parent_folder_id != "null" else None
    existing = await db.db.folders.find_one({
        "workspace_id": folder_in.workspace_id,
        "parent_folder_id": p_id,
        "folder_type": folder_in.folder_type,
        "name": folder_in.name.strip()
    })
    if existing:
        raise HTTPException(status_code=400, detail="A folder with this name already exists in this folder level")

    new_folder = folder_in.dict()
    new_folder["name"] = folder_in.name.strip()
    new_folder["parent_folder_id"] = p_id
    new_folder["created_by"] = current_user.id
    new_folder["created_at"] = datetime.datetime.utcnow()

    res = await db.db.folders.insert_one(new_folder)
    created = await db.db.folders.find_one({"_id": res.inserted_id})
    if created:
        created["_id"] = str(created["_id"])
    return Folder(**created)

@router.get("/folders/workspace/{workspace_id}", response_model=List[Folder])
async def list_workspace_folders(
    workspace_id: str,
    folder_type: Optional[str] = None,
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    await require_service_permission(workspace_id, current_user.id, "assets", "read")

    query: dict = {"workspace_id": workspace_id}
    if folder_type:
        query["folder_type"] = folder_type

    cursor = db.db.folders.find(query)
    items = await cursor.to_list(length=500)

    # Filter out owner-only folders created by other users
    accessible_folders = []
    for it in items:
        if it.get("access_level") == "owner" and str(it.get("created_by")) != str(current_user.id):
            continue
        accessible_folders.append(it)

    # Compute folder size and file count across attachments, filtering out owner-only attachments of other users
    all_attachments = await db.db.attachments.find({}).to_list(length=3000)
    attachments_by_folder = {}
    for att in all_attachments:
        if att.get("access_level") == "owner" and str(att.get("uploaded_by")) != str(current_user.id):
            continue
        f_id = att.get("folder_id")
        if f_id:
            attachments_by_folder.setdefault(str(f_id), []).append(att)

    result = []
    for it in accessible_folders:
        f_id_str = str(it["_id"])
        it["_id"] = f_id_str
        folder_atts = attachments_by_folder.get(f_id_str, [])
        it["file_count"] = len(folder_atts)
        it["total_size"] = sum(int(a.get("size", 0) or 0) for a in folder_atts)
        result.append(Folder(**it))
    return result

@router.put("/folders/{id}", response_model=Folder)
async def update_folder(
    id: str,
    folder_in: FolderUpdate,
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    try:
        folder = await db.db.folders.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Folder ID")

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    await require_service_permission(folder["workspace_id"], current_user.id, "assets", "write")

    update_data = folder_in.dict(exclude_unset=True)
    await db.db.folders.update_one({"_id": ObjectId(id)}, {"$set": update_data})
    
    # Cascade access levels to children files if folder access level changes
    if "access_level" in update_data and update_data["access_level"] != folder.get("access_level", "members"):
        await db.db.attachments.update_many(
            {"folder_id": id},
            {"$set": {"access_level": update_data["access_level"]}, "$unset": {"public_link_enabled": ""}}
        )

    updated = await db.db.folders.find_one({"_id": ObjectId(id)})
    if updated:
        updated["_id"] = str(updated["_id"])
    return Folder(**updated)

@router.delete("/folders/{id}")
async def delete_folder(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    try:
        folder = await db.db.folders.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Folder ID")

    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    await require_service_permission(folder["workspace_id"], current_user.id, "assets", "write")

    parent_id = folder.get("parent_folder_id")
    await db.db.folders.delete_one({"_id": ObjectId(id)})
    # Delete all attachments (assets) belonging to this folder from MinIO and MongoDB
    folder_attachments = await db.db.attachments.find({"folder_id": id}, {"minio_path": 1}).to_list(length=5000)
    for att in folder_attachments:
        _delete_minio_object(att.get("minio_path"))
    await db.db.attachments.delete_many({"folder_id": id})
    # Move child folders to deleted folder's parent
    await db.db.folders.update_many(
        {"parent_folder_id": id},
        {"$set": {"parent_folder_id": parent_id}}
    )
    # Move child documents to deleted folder's parent
    await db.db.documents.update_many(
        {"folder_id": id},
        {"$set": {"folder_id": parent_id}}
    )
    return {"status": "success", "message": "Folder deleted successfully"}

# ==================== UPLOADS & DOWNLOADS ====================

@router.post("/upload", response_model=Attachment)
async def upload_file(
    record_id: str = Form(...),
    field_id: str = Form(...),
    folder_id: Optional[str] = Form(None),
    access_level: Optional[str] = Form("members"),
    workspace_id: Optional[str] = Form(None),
    item_name: Optional[str] = Form(None),
    item_type: Optional[str] = Form(None),
    file: UploadFile = File(...),
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    if workspace_id:
        await require_service_permission(workspace_id, current_user.id, "assets", "write")
    elif folder_id:
        try:
            f_doc = await db.db.folders.find_one({"_id": ObjectId(folder_id)})
            if f_doc and f_doc.get("workspace_id"):
                await require_service_permission(f_doc["workspace_id"], current_user.id, "assets", "write")
        except HTTPException:
            raise
        except Exception:
            pass
    minio_client = get_minio_client()
    
    # Ensure bucket exists
    found = minio_client.bucket_exists(BUCKET_NAME)
    if not found:
        minio_client.make_bucket(BUCKET_NAME)
        
    file_extension = file.filename.split(".")[-1] if "." in file.filename else ""
    object_name = f"{record_id}/{field_id}/{uuid.uuid4()}.{file_extension}"
    
    try:
        # Upload the file
        minio_client.put_object(
            bucket_name=BUCKET_NAME,
            object_name=object_name,
            data=file.file,
            length=-1, # Unknown length for streaming
            part_size=10*1024*1024, # 10MB parts
            content_type=file.content_type
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
        
    resolved_folder_id = folder_id if folder_id and folder_id != "null" else None
    
    # Auto-folder creation if item_name is specified
    if workspace_id and item_name:
        auto_id = await get_or_create_auto_folder(workspace_id, item_name, item_type or "uploads", current_user.id)
        if auto_id:
            resolved_folder_id = auto_id

    # Compute real file size from MinIO or uploaded stream
    file_size = 0
    try:
        stat = minio_client.stat_object(BUCKET_NAME, object_name)
        file_size = stat.size
    except Exception:
        file_size = getattr(file, "size", 0) or 0

    new_attachment = AttachmentInDB(
        record_id=record_id,
        field_id=field_id,
        file_name=file.filename,
        minio_path=object_name,
        size=file_size,
        mime_type=file.content_type,
        folder_id=resolved_folder_id,
        access_level=access_level,
        uploaded_by=current_user.id
    )
    
    result = await db.db.attachments.insert_one(new_attachment.dict(by_alias=True, exclude={"id"}))
    created_attachment = await db.db.attachments.find_one({"_id": result.inserted_id})
    if created_attachment and "_id" in created_attachment:
        created_attachment["id"] = str(created_attachment["_id"])
        created_attachment["_id"] = str(created_attachment["_id"])
    return Attachment(**created_attachment)

@router.post("/upload/public", response_model=Attachment)
async def upload_file_public(
    record_id: str = Form(...),
    field_id: str = Form(...),
    workspace_id: Optional[str] = Form(None),
    item_name: Optional[str] = Form(None),
    item_type: Optional[str] = Form(None),
    file: UploadFile = File(...),
) -> Any:
    """
    Upload a file to MinIO publicly (unauthenticated) and auto-group into folders.
    """
    minio_client = get_minio_client()
    
    # Ensure bucket exists
    found = minio_client.bucket_exists(BUCKET_NAME)
    if not found:
        minio_client.make_bucket(BUCKET_NAME)
        
    file_extension = file.filename.split(".")[-1] if "." in file.filename else ""
    object_name = f"{record_id}/{field_id}/{uuid.uuid4()}.{file_extension}"
    
    try:
        # Upload the file
        minio_client.put_object(
            bucket_name=BUCKET_NAME,
            object_name=object_name,
            data=file.file,
            length=-1, # Unknown length for streaming
            part_size=10*1024*1024, # 10MB parts
            content_type=file.content_type
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
        
    resolved_folder_id = None
    
    # Auto-folder creation if item_name is specified (uses "anonymous" creator ID for public uploads)
    if workspace_id and item_name:
        auto_id = await get_or_create_auto_folder(workspace_id, item_name, item_type or "uploads", "anonymous")
        if auto_id:
            resolved_folder_id = auto_id

    # Compute real file size from MinIO or uploaded stream
    file_size = 0
    try:
        stat = minio_client.stat_object(BUCKET_NAME, object_name)
        file_size = stat.size
    except Exception:
        file_size = getattr(file, "size", 0) or 0

    new_attachment = AttachmentInDB(
        record_id=record_id,
        field_id=field_id,
        file_name=file.filename,
        minio_path=object_name,
        size=file_size,
        mime_type=file.content_type,
        folder_id=resolved_folder_id,
        access_level="public",
        uploaded_by="anonymous"
    )
    
    result = await db.db.attachments.insert_one(new_attachment.dict(by_alias=True, exclude={"id"}))
    created_attachment = await db.db.attachments.find_one({"_id": result.inserted_id})
    if created_attachment and "_id" in created_attachment:
        created_attachment["id"] = str(created_attachment["_id"])
        created_attachment["_id"] = str(created_attachment["_id"])
    return Attachment(**created_attachment)

@router.put("/attachments/{id}", response_model=Attachment)
async def update_attachment_permissions(
    id: str,
    payload: dict,
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    try:
        att = await db.db.attachments.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Attachment ID")
        
    if not att:
        raise HTTPException(status_code=404, detail="Attachment not found")

    folder = None
    if att.get("folder_id"):
        try:
            folder = await db.db.folders.find_one({"_id": ObjectId(att["folder_id"])})
            if folder and folder.get("workspace_id"):
                await require_service_permission(folder["workspace_id"], current_user.id, "assets", "write")
        except HTTPException:
            raise
        except Exception:
            pass
    elif att.get("record_id") and ObjectId.is_valid(att["record_id"]):
        ws_doc = await db.db.workspaces.find_one({"_id": ObjectId(att["record_id"])})
        if ws_doc:
            await require_service_permission(str(ws_doc["_id"]), current_user.id, "assets", "write")

    update_fields = {}
    if "access_level" in payload:
        access_level = payload["access_level"]
        if access_level not in ("public", "members", "owner"):
            raise HTTPException(status_code=422, detail="Invalid asset access level")
        if access_level == "public" and await _has_owner_only_folder(folder):
            raise HTTPException(status_code=409, detail="This file is in an owner-only folder. Change the folder's access or move the file before making it public.")
        update_fields["access_level"] = access_level
        if folder and folder.get("workspace_id"):
            update_fields["public_link_enabled"] = access_level == "public"
    if "folder_id" in payload:
        f_id = payload["folder_id"]
        update_fields["folder_id"] = f_id if f_id and f_id != "null" else None

    if update_fields:
        await db.db.attachments.update_one({"_id": ObjectId(id)}, {"$set": update_fields})
        
    updated = await db.db.attachments.find_one({"_id": ObjectId(id)})
    if updated:
        updated["_id"] = str(updated["_id"])
    return Attachment(**updated)

@router.delete("/attachments/{id}")
async def delete_attachment(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    try:
        att = await db.db.attachments.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Attachment ID")
        
    if not att:
        raise HTTPException(status_code=404, detail="Attachment not found")

    if att.get("folder_id"):
        try:
            f_doc = await db.db.folders.find_one({"_id": ObjectId(att["folder_id"])})
            if f_doc and f_doc.get("workspace_id"):
                await require_service_permission(f_doc["workspace_id"], current_user.id, "assets", "write")
        except HTTPException:
            raise
        except Exception:
            pass
    elif att.get("record_id") and ObjectId.is_valid(att["record_id"]):
        ws_doc = await db.db.workspaces.find_one({"_id": ObjectId(att["record_id"])})
        if ws_doc:
            await require_service_permission(str(ws_doc["_id"]), current_user.id, "assets", "write")

    _delete_minio_object(att.get("minio_path"))
    await db.db.attachments.delete_one({"_id": ObjectId(id)})
    return {"status": "success", "message": "File deleted successfully"}

@router.get("/download/{attachment_id}")
async def download_file(
    attachment_id: str,
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    from bson import ObjectId
    try:
        attachment_doc = await db.db.attachments.find_one({"_id": ObjectId(attachment_id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Attachment ID")
    if not attachment_doc:
        raise HTTPException(status_code=404, detail="Attachment not found")

    folder = None
    if attachment_doc.get("folder_id"):
        try:
            folder = await db.db.folders.find_one({"_id": ObjectId(attachment_doc["folder_id"])})
        except Exception:
            folder = None

    effective_access = await _effective_attachment_access(attachment_doc, folder)

    if effective_access == "owner":
        is_owner = (str(attachment_doc.get("uploaded_by")) == str(current_user.id))
        if not is_owner and folder and str(folder.get("created_by")) == str(current_user.id):
            is_owner = True
        if not is_owner:
            raise HTTPException(status_code=403, detail="Only the file owner has access to this asset")
        
    minio_client = get_minio_client()
    url = minio_client.presigned_get_object(
        bucket_name=BUCKET_NAME,
        object_name=attachment_doc["minio_path"]
    )
    if settings.MINIO_PUBLIC_URL:
        public_base = settings.MINIO_PUBLIC_URL.rstrip("/")
        url = url.replace(f"http://{settings.MINIO_ENDPOINT}", public_base).replace(f"https://{settings.MINIO_ENDPOINT}", public_base)
    elif "minio:" in url:
        url = url.replace("minio:9000", "localhost:9000")
    elif "127.0.0.1:" in url:
        url = url.replace("127.0.0.1:9000", "localhost:9000")
    return {"url": url}

@router.get("/download/public/{attachment_id}")
async def download_file_public(
    attachment_id: str,
    request: Request,
    token: Optional[str] = None,
    authorization: Optional[str] = Header(None)
) -> Any:
    from bson import ObjectId
    try:
        attachment_doc = await db.db.attachments.find_one({"_id": ObjectId(attachment_id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Attachment ID")
        
    if not attachment_doc:
        raise HTTPException(status_code=404, detail="Attachment not found")

    # Resolve parent folder to enforce inherited privacy
    folder = None
    if attachment_doc.get("folder_id"):
        try:
            folder = await db.db.folders.find_one({"_id": ObjectId(attachment_doc["folder_id"])})
        except Exception:
            folder = None

    effective_access = await _effective_attachment_access(attachment_doc, folder)

    accept_header = request.headers.get("accept", "")
    is_html_request = "text/html" in accept_header

    # Enforce permissions
    if effective_access in ["members", "owner"]:
        user = await get_user_from_token_or_header(authorization, token)
        if not user:
            if is_html_request:
                return HTMLResponse(
                    status_code=401,
                    content="""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Access Restricted | DCollect Assets</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #f8fafc; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; padding: 20px; box-sizing: border-box; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 16px; padding: 40px; max-width: 440px; text-align: center; box-shadow: 0 20px 25px -5px rgba(0,0,0,0.5); }
    .icon { width: 56px; height: 56px; background: rgba(239, 68, 68, 0.15); color: #f87171; border-radius: 50%; display: flex; align-items: center; justify-content: center; margin: 0 auto 20px; font-size: 26px; }
    h1 { font-size: 20px; font-weight: 800; margin: 0 0 10px; color: #ffffff; }
    p { font-size: 13px; color: #94a3b8; line-height: 1.6; margin: 0 0 20px; }
    .badge { display: inline-block; background: rgba(239, 68, 68, 0.2); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.4); padding: 4px 12px; border-radius: 999px; font-size: 11px; font-weight: 700; text-transform: uppercase; margin-bottom: 16px; }
  </style>
</head>
<body>
  <div class="card">
    <div class="icon">🔒</div>
    <div class="badge">Permission Required</div>
    <h1>Access Restricted</h1>
    <p>This asset is protected under <strong>Workspace Security Policies</strong>. Direct unauthenticated access is forbidden in incognito or anonymous browsing.</p>
  </div>
</body>
</html>"""
                )
            raise HTTPException(status_code=401, detail="Authentication required for this secure asset")
        
        # If Owner: only the uploader or folder creator can access
        if effective_access == "owner":
            is_owner = (str(attachment_doc.get("uploaded_by")) == str(user.id))
            if not is_owner and folder and str(folder.get("created_by")) == str(user.id):
                is_owner = True
            if not is_owner:
                if is_html_request:
                    return HTMLResponse(
                        status_code=403,
                        content="""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"><title>403 Forbidden | DCollect</title>
  <style>
    body { font-family: -apple-system, sans-serif; background: #0f172a; color: #f8fafc; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 16px; padding: 40px; max-width: 440px; text-align: center; }
    .icon { font-size: 32px; margin-bottom: 16px; }
    h1 { font-size: 20px; margin: 0 0 10px; }
    p { font-size: 13px; color: #94a3b8; }
  </style>
</head>
<body>
  <div class="card">
    <div class="icon">🚫</div>
    <h1>Access Denied</h1>
    <p>Only the owner who uploaded this asset has permission to view or download it.</p>
  </div>
</body>
</html>"""
                    )
                raise HTTPException(status_code=403, detail="Only the file owner has access to this asset")

        # If Members: verify workspace membership
        elif effective_access == "members":
            # If the user is the uploader, they always have access
            if str(attachment_doc.get("uploaded_by")) != str(user.id):
                workspace_id = None
                if folder:
                    workspace_id = folder.get("workspace_id")
                if not workspace_id and attachment_doc.get("record_id"):
                    rec_id = attachment_doc["record_id"]
                    if ObjectId.is_valid(rec_id):
                        ws = await db.db.workspaces.find_one({"_id": ObjectId(rec_id)})
                        if ws:
                            workspace_id = str(ws["_id"])
                        else:
                            doc = await db.db.documents.find_one({"_id": ObjectId(rec_id)})
                            if doc:
                                workspace_id = doc.get("workspace_id")
                            else:
                                form = await db.db.forms.find_one({"_id": ObjectId(rec_id)})
                                if form:
                                    workspace_id = form.get("workspace_id")
                    elif rec_id == "documents":
                        user_membership = await db.db.members.find_one({"user_id": user.id})
                        if user_membership:
                            workspace_id = user_membership.get("workspace_id")

                if workspace_id:
                    member = await db.db.members.find_one({
                        "workspace_id": workspace_id,
                        "user_id": user.id
                    })
                    if not member:
                        if is_html_request:
                            return HTMLResponse(
                                status_code=403,
                                content="""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"><title>403 Forbidden | DCollect</title>
  <style>
    body { font-family: -apple-system, sans-serif; background: #0f172a; color: #f8fafc; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 16px; padding: 40px; max-width: 440px; text-align: center; }
    .icon { font-size: 32px; margin-bottom: 16px; }
    h1 { font-size: 20px; margin: 0 0 10px; }
    p { font-size: 13px; color: #94a3b8; }
  </style>
</head>
<body>
  <div class="card">
    <div class="icon">🔒</div>
    <h1>Members Only</h1>
    <p>You must be an active member of this workspace to access this asset.</p>
  </div>
</body>
</html>"""
                            )
                        raise HTTPException(status_code=403, detail="Access denied: You are not a member of this workspace")
                else:
                    user_ws = await db.db.members.find_one({"user_id": user.id})
                    if not user_ws:
                        raise HTTPException(status_code=403, detail="Access denied: Restricted asset")
            
    # Stream the file directly so image preview URLs work reliably without broken images
    minio_client = get_minio_client()
    mime_type = attachment_doc.get("mime_type") or "application/octet-stream"
    filename = attachment_doc.get("file_name") or "file"
    try:
        minio_response = minio_client.get_object(
            bucket_name=BUCKET_NAME,
            object_name=attachment_doc["minio_path"]
        )
        return StreamingResponse(
            minio_response.stream(32 * 1024),
            media_type=mime_type,
            headers={
                "Content-Disposition": f"inline; filename*=UTF-8''{quote(filename, safe='')}",
                "Cache-Control": "no-store",
            }
        )
    except Exception:
        url = minio_client.presigned_get_object(
            bucket_name=BUCKET_NAME,
            object_name=attachment_doc["minio_path"]
        )
        if settings.MINIO_PUBLIC_URL:
            public_base = settings.MINIO_PUBLIC_URL.rstrip("/")
            url = url.replace(f"http://{settings.MINIO_ENDPOINT}", public_base).replace(f"https://{settings.MINIO_ENDPOINT}", public_base)
        elif "minio:" in url:
            url = url.replace("minio:9000", "localhost:9000")
        elif "127.0.0.1:" in url:
            url = url.replace("127.0.0.1:9000", "localhost:9000")
        return RedirectResponse(url=url)

@router.get("/record/{record_id}", response_model=List[Attachment])
async def get_record_attachments(
    record_id: str,
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    cursor = db.db.attachments.find({"record_id": record_id})
    attachments = await cursor.to_list(length=200)

    f_ids = [ObjectId(a["folder_id"]) for a in attachments if a.get("folder_id") and ObjectId.is_valid(a["folder_id"])]
    folders = await db.db.folders.find({"_id": {"$in": f_ids}}).to_list(length=100) if f_ids else []
    folders_by_id = {str(f["_id"]): f for f in folders}

    visible = []
    for att in attachments:
        # Check direct owner restriction
        if att.get("access_level") == "owner" and str(att.get("uploaded_by")) != str(current_user.id):
            continue
        # Check folder inheritance
        f_id = att.get("folder_id")
        if f_id:
            parent_folder = folders_by_id.get(str(f_id))
            if parent_folder and parent_folder.get("access_level") == "owner" and str(parent_folder.get("created_by")) != str(current_user.id):
                continue
        if "_id" in att:
            att["_id"] = str(att["_id"])
        visible.append(Attachment(**att))
    return visible

@router.get("/workspace/{workspace_id}", response_model=List[Attachment])
async def get_workspace_attachments(
    workspace_id: str,
    search: Optional[str] = None,
    limit: int = Query(500, ge=1, le=1000),
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    # Find all attachments belonging to this workspace (via matching member workspace validation)
    await require_service_permission(workspace_id, current_user.id, "assets", "read")

    # In our uploads, we saved record_id="documents" or workspace_id/form_id/etc.
    # To associate files with a workspace, we fetch all files uploaded by members of this workspace, 
    # or files associated with records in this workspace, or simply look up files in the workspace.
    docs = await db.db.documents.find({"workspace_id": workspace_id}).to_list(length=500)
    doc_ids = [str(d["_id"]) for d in docs]
    
    # Query files where record_id is "documents" or folder matches folders in the workspace, 
    # or the upload record matches a document ID in the workspace
    folders = await db.db.folders.find({"workspace_id": workspace_id}).to_list(length=500)
    folders_by_id = {str(f["_id"]): f for f in folders}
    folder_ids = list(folders_by_id.keys())
    
    base_or = [
        {"folder_id": {"$in": folder_ids}},
        {"field_id": {"$in": doc_ids}},
        {"record_id": workspace_id},
        {"record_id": "documents"} # Default document assets
    ]
    if search and search.strip():
        escaped = re.escape(search.strip())
        query = {
            "$and": [
                {"$or": base_or},
                {"$or": [
                    {"file_name": {"$regex": escaped, "$options": "i"}},
                    {"mime_type": {"$regex": escaped, "$options": "i"}},
                ]}
            ]
        }
    else:
        query = {"$or": base_or}
    
    cursor = db.db.attachments.find(query).sort("uploaded_at", -1)
    attachments = await cursor.to_list(length=limit)

    visible_attachments = []
    for att in attachments:
        # Check direct owner restriction: if asset has access_level == "owner", it must ONLY be visible to the user who uploaded it
        if att.get("access_level") == "owner" and str(att.get("uploaded_by")) != str(current_user.id):
            continue
            
        # Check folder inheritance: if file's folder has access_level == "owner" and created_by != current_user.id, hide it
        f_id = att.get("folder_id")
        if f_id:
            parent_folder = folders_by_id.get(str(f_id))
            if parent_folder and parent_folder.get("access_level") == "owner" and str(parent_folder.get("created_by")) != str(current_user.id):
                continue

        if "_id" in att:
            att["_id"] = str(att["_id"])
        visible_attachments.append(Attachment(**att))

    return visible_attachments

@router.get("/folders/{id}/zip")
async def download_folder_zip(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    try:
        root_folder = await db.db.folders.find_one({"_id": ObjectId(id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Folder ID")
        
    if not root_folder:
        raise HTTPException(status_code=404, detail="Folder not found")

    await require_service_permission(root_folder["workspace_id"], current_user.id, "assets", "read")

    # In-memory ZIP buffer
    zip_buffer = io.BytesIO()
    
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        async def add_folder_to_zip(folder_id_str: str, current_path: str):
            # 1. Fetch and write all child folders recursively
            child_folders = await db.db.folders.find({"parent_folder_id": folder_id_str}).to_list(length=100)
            for folder in child_folders:
                folder_name = folder.get("name", "Unnamed_Folder").replace("/", "_")
                new_path = f"{current_path}{folder_name}/"
                await add_folder_to_zip(str(folder["_id"]), new_path)

            # 2. If it's a document/notes folder, write document notes
            docs = await db.db.documents.find({"folder_id": folder_id_str}).to_list(length=500)
            for doc in docs:
                title = doc.get("title", "Untitled").replace("/", "_").replace(" ", "_")
                content = doc.get("content", "")
                html_doc = f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>{title}</title></head><body><h1>{title}</h1>{content}</body></html>"
                zip_file.writestr(f"{current_path}{title}.html", html_doc)

            # 3. If it's an assets folder or has attachments, fetch from MinIO
            attachments = await db.db.attachments.find({"folder_id": folder_id_str}).to_list(length=500)
            minio_client = get_minio_client()
            for att in attachments:
                file_name = att.get("file_name", "file").replace("/", "_")
                minio_path = att.get("minio_path")
                if minio_path:
                    try:
                        # Fetch file from MinIO bucket
                        minio_response = minio_client.get_object(BUCKET_NAME, minio_path)
                        file_data = minio_response.read()
                        zip_file.writestr(f"{current_path}{file_name}", file_data)
                    except Exception as err:
                        print(f"Failed to fetch {file_name} from MinIO: {err}")

        # Start zipping from root folder
        root_folder_name = root_folder.get("name", "Archive").replace("/", "_")
        await add_folder_to_zip(id, f"{root_folder_name}/")

    zip_buffer.seek(0)
    
    # Return streaming zip file
    safe_name = root_folder_name.replace(" ", "_")
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}.zip"'
        }
    )
