import logging
from datetime import datetime
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status, BackgroundTasks
from bson import ObjectId

from app.db.mongodb import db
from app.api.deps import get_current_active_user, require_service_permission, require_any_service_permission
from app.schemas.user import UserInDB
from app.schemas.email_automation import (
    EmailConfigCreate,
    EmailConfigUpdate,
    EmailConfigTestRequest,
    EmailRecipientCreate,
    EmailRecipientUpdate,
    EmailRecipientBulkImport,
    MoveGroupRequest,
    EmailCampaignCreate,
    EmailCampaignUpdate,
    EmailCampaignSendRequest,
)
from app.core.email_service import send_single_email, substitute_template_variables
from app.core.invoice_templates import render_invoice_html, render_invoice_pdf_async
from app.core.minio import get_minio_client
from app.api.v1.storage import BUCKET_NAME

logger = logging.getLogger(__name__)
router = APIRouter()

# ─────────────────────────────────────────────────────────────────────────────
# 1. EMAIL DELIVERY CONFIGURATIONS (Multiple Delivery Options in Settings)
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/configurations")
async def list_email_configurations(
    workspace_id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    await require_any_service_permission(workspace_id, current_user.id, [("emails", "read"), ("settings", "read")])

    cursor = db.db.email_configurations.find({"workspace_id": workspace_id}).sort("created_at", -1)
    configs = []
    async for doc in cursor:
        doc["id"] = str(doc["_id"])
        doc["_id"] = str(doc["_id"])
        # Mask password / API key for safety
        if doc.get("smtp_password"):
            doc["smtp_password_masked"] = "••••••••"
        if doc.get("api_key"):
            doc["api_key_masked"] = "••••••••"
        configs.append(doc)
    return configs


@router.post("/configurations")
async def create_email_configuration(
    config_in: EmailConfigCreate,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    await require_service_permission(config_in.workspace_id, current_user.id, "settings", "write")

    doc = config_in.dict()
    doc["created_at"] = datetime.utcnow()
    doc["updated_at"] = datetime.utcnow()
    doc["created_by"] = current_user.id

    # If set as default, remove default flag from others in the same workspace
    if doc.get("is_default"):
        await db.db.email_configurations.update_many(
            {"workspace_id": config_in.workspace_id},
            {"$set": {"is_default": False}}
        )

    res = await db.db.email_configurations.insert_one(doc)
    created = await db.db.email_configurations.find_one({"_id": res.inserted_id})
    created["id"] = str(created["_id"])
    created["_id"] = str(created["_id"])
    return created


@router.put("/configurations/{id}")
async def update_email_configuration(
    id: str,
    config_in: EmailConfigUpdate,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid config ID format")

    existing = await db.db.email_configurations.find_one({"_id": ObjectId(id)})
    if not existing:
        raise HTTPException(status_code=404, detail="Email configuration not found")

    await require_service_permission(existing["workspace_id"], current_user.id, "settings", "write")

    update_data = {k: v for k, v in config_in.dict(exclude_unset=True).items() if v is not None}
    update_data["updated_at"] = datetime.utcnow()

    if update_data.get("is_default"):
        await db.db.email_configurations.update_many(
            {"workspace_id": existing["workspace_id"]},
            {"$set": {"is_default": False}}
        )

    await db.db.email_configurations.update_one({"_id": ObjectId(id)}, {"$set": update_data})
    updated = await db.db.email_configurations.find_one({"_id": ObjectId(id)})
    updated["id"] = str(updated["_id"])
    updated["_id"] = str(updated["_id"])
    return updated


@router.delete("/configurations/{id}")
async def delete_email_configuration(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid config ID format")

    existing = await db.db.email_configurations.find_one({"_id": ObjectId(id)})
    if not existing:
        raise HTTPException(status_code=404, detail="Email configuration not found")

    await require_service_permission(existing["workspace_id"], current_user.id, "settings", "write")

    await db.db.email_configurations.delete_one({"_id": ObjectId(id)})
    return {"status": "success", "message": "Email configuration deleted"}


@router.post("/configurations/{id}/test")
async def test_email_configuration(
    id: str,
    test_req: EmailConfigTestRequest,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    """Sends a live test email to verify SMTP / API credentials."""
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid config ID format")

    config = await db.db.email_configurations.find_one({"_id": ObjectId(id)})
    if not config:
        raise HTTPException(status_code=404, detail="Email configuration not found")

    await require_service_permission(config["workspace_id"], current_user.id, "settings", "write")

    test_html = f"""
    <div style="font-family: sans-serif; padding: 24px; max-width: 500px; margin: 0 auto; border: 1px solid #e2e8f0; border-radius: 8px;">
      <h2 style="color: #2563eb; margin-top: 0;">Test Email Delivery Successful!</h2>
      <p style="color: #475569;">Your email configuration <strong>{config.get('name')}</strong> ({config.get('provider').upper()}) was successfully verified on DCollect.</p>
      <div style="background: #f8fafc; padding: 12px; border-radius: 6px; font-size: 13px; color: #64748b;">
        <div><strong>Sender:</strong> {config.get('from_name')} &lt;{config.get('from_email')}&gt;</div>
        <div><strong>Timestamp:</strong> {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}</div>
      </div>
    </div>
    """

    try:
        await send_single_email(
            config=config,
            to_email=test_req.test_recipient,
            subject=f"[DCollect Test] Configuration '{config.get('name')}' is working!",
            body_content=test_html,
            body_type="html"
        )
        return {"status": "success", "message": f"Test email sent to {test_req.test_recipient}"}
    except Exception as e:
        logger.error(f"Email config test failed: {e}")
        raise HTTPException(status_code=400, detail=f"Email delivery failed: {str(e)}")


# ─────────────────────────────────────────────────────────────────────────────
# 2. EMAIL RECIPIENTS / AUDIENCE LISTS
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/recipients")
async def list_recipients(
    workspace_id: str,
    group: Optional[str] = None,
    search: Optional[str] = None,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    await require_service_permission(workspace_id, current_user.id, "emails", "read")

    query: dict = {"workspace_id": workspace_id}
    if group and group != "all":
        query["group"] = group

    if search:
        query["$or"] = [
            {"name": {"$regex": search, "$options": "i"}},
            {"email": {"$regex": search, "$options": "i"}},
            {"company": {"$regex": search, "$options": "i"}},
            {"group": {"$regex": search, "$options": "i"}}
        ]

    cursor = db.db.email_recipients.find(query).sort("created_at", -1)
    recipients = []
    async for doc in cursor:
        doc["id"] = str(doc["_id"])
        doc["_id"] = str(doc["_id"])
        doc["group"] = doc.get("group") or "General"
        recipients.append(doc)
    return recipients


@router.get("/recipients/groups")
async def list_recipient_groups(
    workspace_id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    """Lists distinct recipient groups and member counts in workspace."""
    await require_service_permission(workspace_id, current_user.id, "emails", "read")

    pipeline = [
        {"$match": {"workspace_id": workspace_id}},
        {"$group": {"_id": {"$ifNull": ["$group", "General"]}, "count": {"$sum": 1}}},
        {"$sort": {"_id": 1}}
    ]
    counts_by_group = {}
    async for doc in db.db.email_recipients.aggregate(pipeline):
        grp_name = str(doc["_id"] or "General")
        counts_by_group[grp_name] = doc["count"]

    # Include groups configured in Workspace Settings -> Email Configurations
    configured_groups = []
    try:
        ws = await db.db.workspaces.find_one({"_id": ObjectId(workspace_id)})
        if ws:
            configured_groups = ws.get("settings", {}).get("email_groups", []) or []
    except Exception:
        configured_groups = []

    all_group_names = []
    for g in ["General", *configured_groups, *counts_by_group.keys()]:
        clean = str(g).strip()
        if clean and clean not in all_group_names:
            all_group_names.append(clean)

    return [
        {"group": name, "name": name, "count": counts_by_group.get(name, 0)}
        for name in all_group_names
    ]


@router.post("/recipients")
async def add_recipient(
    recipient_in: EmailRecipientCreate,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    await require_service_permission(recipient_in.workspace_id, current_user.id, "emails", "write")

    email_clean = recipient_in.email.lower().strip()
    target_group = (recipient_in.group or "General").strip()

    # Validation: Duplicate emails within the same group are forbidden!
    existing = await db.db.email_recipients.find_one({
        "workspace_id": recipient_in.workspace_id,
        "email": {"$regex": f"^{email_clean}$", "$options": "i"},
        "group": target_group
    })
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Email '{recipient_in.email}' is already registered in group '{target_group}'. Duplicate emails within the same group are not permitted."
        )

    doc = recipient_in.dict()
    doc["email"] = email_clean
    doc["group"] = target_group
    doc["created_at"] = datetime.utcnow()
    res = await db.db.email_recipients.insert_one(doc)
    created = await db.db.email_recipients.find_one({"_id": res.inserted_id})
    created["id"] = str(created["_id"])
    created["_id"] = str(created["_id"])
    return created


@router.patch("/recipients/{id}/group")
async def move_recipient_group(
    id: str,
    move_in: MoveGroupRequest,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    """Changes/moves a recipient to a new group, enforcing no duplicate emails in the target group."""
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid ID")

    rec = await db.db.email_recipients.find_one({"_id": ObjectId(id)})
    if not rec:
        raise HTTPException(status_code=404, detail="Recipient not found")

    await require_service_permission(rec["workspace_id"], current_user.id, "emails", "write")

    target_group = move_in.target_group.strip()
    if not target_group:
        raise HTTPException(status_code=400, detail="Target group name cannot be empty.")

    # Validation: Check if email already exists in target group!
    existing = await db.db.email_recipients.find_one({
        "workspace_id": rec["workspace_id"],
        "email": {"$regex": f"^{rec['email'].lower()}$", "$options": "i"},
        "group": target_group,
        "_id": {"$ne": ObjectId(id)}
    })
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot move contact: Email '{rec['email']}' already exists in destination group '{target_group}'."
        )

    await db.db.email_recipients.update_one(
        {"_id": ObjectId(id)},
        {"$set": {"group": target_group, "updated_at": datetime.utcnow()}}
    )
    updated = await db.db.email_recipients.find_one({"_id": ObjectId(id)})
    updated["id"] = str(updated["_id"])
    updated["_id"] = str(updated["_id"])
    return updated


@router.post("/recipients/bulk")
async def bulk_import_recipients(
    bulk_in: EmailRecipientBulkImport,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    await require_service_permission(bulk_in.workspace_id, current_user.id, "emails", "write")

    default_group = (bulk_in.group or "General").strip()

    # Pre-fetch existing emails with groups to enforce duplicate prevention
    existing_cursor = db.db.email_recipients.find(
        {"workspace_id": bulk_in.workspace_id},
        {"email": 1, "group": 1}
    )
    existing_pairs = set()
    async for r in existing_cursor:
        existing_pairs.add((r.get("email", "").lower().strip(), (r.get("group") or "General").strip()))

    docs = []
    seen_in_batch = set()
    skipped_count = 0

    for r in bulk_in.recipients:
        em = r.email.lower().strip()
        grp = (r.group or default_group).strip()
        key = (em, grp)
        if key in existing_pairs or key in seen_in_batch:
            skipped_count += 1
            continue

        seen_in_batch.add(key)
        d = r.dict()
        d["email"] = em
        d["group"] = grp
        d["workspace_id"] = bulk_in.workspace_id
        d["created_at"] = datetime.utcnow()
        docs.append(d)

    if docs:
        await db.db.email_recipients.insert_many(docs)

    return {
        "status": "success",
        "group": default_group,
        "imported_count": len(docs),
        "skipped_count": skipped_count
    }


@router.delete("/recipients/{id}")
async def delete_recipient(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid ID")

    rec = await db.db.email_recipients.find_one({"_id": ObjectId(id)})
    if not rec:
        raise HTTPException(status_code=404, detail="Recipient not found")

    await require_service_permission(rec["workspace_id"], current_user.id, "emails", "write")

    await db.db.email_recipients.delete_one({"_id": ObjectId(id)})
    return {"status": "success"}


# ─────────────────────────────────────────────────────────────────────────────
# 3. EMAIL AUTOMATION CAMPAIGNS & BULK SENDING ENGINE
# ─────────────────────────────────────────────────────────────────────────────

async def execute_bulk_campaign(campaign_id: str):
    """Background task that sends campaign emails one by one with rate logging."""
    campaign = await db.db.email_campaigns.find_one({"_id": ObjectId(campaign_id)})
    if not campaign:
        return

    config = await db.db.email_configurations.find_one({"_id": ObjectId(campaign["sender_config_id"])})
    if not config:
        logger.error(f"Cannot run campaign {campaign_id}: sender configuration not found.")
        await db.db.email_campaigns.update_one(
            {"_id": ObjectId(campaign_id)},
            {"$set": {"status": "failed"}}
        )
        return

    # Pre-render invoice attachments as real binary PDFs and fetch workspace asset files
    attached_invoices = []
    if campaign.get("attached_invoice_ids"):
        for inv_id in campaign["attached_invoice_ids"]:
            if ObjectId.is_valid(inv_id):
                inv = await db.db.invoices.find_one({"_id": ObjectId(inv_id)})
                if inv:
                    inv_pdf = await render_invoice_pdf_async(inv)
                    fname = f"Invoice_{inv.get('invoice_number', 'document')}.pdf"
                    attached_invoices.append({
                        "filename": fname,
                        "content": inv_pdf,
                        "content_type": "application/pdf"
                    })

    if campaign.get("attached_asset_ids"):
        minio_client = get_minio_client()
        for asset_id in campaign["attached_asset_ids"]:
            if ObjectId.is_valid(asset_id):
                asset_doc = await db.db.attachments.find_one({"_id": ObjectId(asset_id)})
                if asset_doc and asset_doc.get("minio_path"):
                    try:
                        resp = minio_client.get_object(BUCKET_NAME, asset_doc["minio_path"])
                        try:
                            asset_bytes = resp.read()
                        finally:
                            resp.close()
                            resp.release_conn()
                        attached_invoices.append({
                            "filename": asset_doc.get("file_name") or "attachment",
                            "content": asset_bytes,
                            "content_type": asset_doc.get("mime_type") or "application/octet-stream",
                        })
                    except Exception as e:
                        logger.error(f"Failed to fetch asset {asset_id} from MinIO for campaign {campaign_id}: {e}")

    recipients = campaign.get("recipients", [])
    sent_count = 0
    failed_count = 0

    await db.db.email_campaigns.update_one(
        {"_id": ObjectId(campaign_id)},
        {"$set": {"status": "sending"}}
    )

    for idx, r in enumerate(recipients):
        r_email = r.get("email")
        # Personalize subject and body
        personalized_subject = substitute_template_variables(campaign.get("subject", ""), r)
        personalized_body = substitute_template_variables(campaign.get("body_content", ""), r)

        try:
            await send_single_email(
                config=config,
                to_email=r_email,
                subject=personalized_subject,
                body_content=personalized_body,
                body_type=campaign.get("body_type", "html"),
                attachments=attached_invoices
            )
            r["status"] = "sent"
            r["sent_at"] = datetime.utcnow()
            r["error"] = None
            sent_count += 1
        except Exception as e:
            logger.error(f"Campaign delivery failed for {r_email}: {e}")
            r["status"] = "failed"
            r["error"] = str(e)
            failed_count += 1

        # Periodic status update
        if (idx + 1) % 5 == 0 or (idx + 1) == len(recipients):
            await db.db.email_campaigns.update_one(
                {"_id": ObjectId(campaign_id)},
                {
                    "$set": {
                        "recipients": recipients,
                        "stats.sent": sent_count,
                        "stats.failed": failed_count,
                    }
                }
            )

    final_status = "completed" if failed_count == 0 else ("failed" if sent_count == 0 else "completed")
    await db.db.email_campaigns.update_one(
        {"_id": ObjectId(campaign_id)},
        {
            "$set": {
                "status": final_status,
                "recipients": recipients,
                "stats.sent": sent_count,
                "stats.failed": failed_count,
                "completed_at": datetime.utcnow()
            }
        }
    )


@router.get("/campaigns")
async def list_campaigns(
    workspace_id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    await require_service_permission(workspace_id, current_user.id, "emails", "read")

    cursor = db.db.email_campaigns.find({"workspace_id": workspace_id}).sort("created_at", -1)
    campaigns = []
    async for doc in cursor:
        doc["id"] = str(doc["_id"])
        doc["_id"] = str(doc["_id"])
        campaigns.append(doc)
    return campaigns


@router.post("/campaigns")
async def create_campaign(
    campaign_in: EmailCampaignCreate,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    await require_service_permission(campaign_in.workspace_id, current_user.id, "emails", "write")

    doc = campaign_in.dict()
    doc["created_at"] = datetime.utcnow()
    doc["updated_at"] = datetime.utcnow()
    doc["created_by"] = current_user.id
    doc["status"] = "draft"
    doc["stats"] = {
        "total": len(doc.get("recipients", [])),
        "sent": 0,
        "failed": 0
    }

    res = await db.db.email_campaigns.insert_one(doc)
    created = await db.db.email_campaigns.find_one({"_id": res.inserted_id})
    created["id"] = str(created["_id"])
    created["_id"] = str(created["_id"])
    return created


@router.get("/campaigns/{id}")
async def get_campaign(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid ID")

    c = await db.db.email_campaigns.find_one({"_id": ObjectId(id)})
    if not c:
        raise HTTPException(status_code=404, detail="Campaign not found")

    await require_service_permission(c["workspace_id"], current_user.id, "emails", "read")

    c["id"] = str(c["_id"])
    c["_id"] = str(c["_id"])
    return c


@router.post("/campaigns/{id}/send")
async def trigger_send_campaign(
    id: str,
    background_tasks: BackgroundTasks,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    """Dispatches campaign execution or schedules for future date."""
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid ID")

    c = await db.db.email_campaigns.find_one({"_id": ObjectId(id)})
    if not c:
        raise HTTPException(status_code=404, detail="Campaign not found")

    await require_service_permission(c["workspace_id"], current_user.id, "emails", "write")

    if not c.get("recipients"):
        raise HTTPException(status_code=400, detail="Campaign has no recipients.")

    send_type = c.get("send_type", "immediate")
    scheduled_at = c.get("scheduled_at")
    repeat_interval = c.get("repeat_interval", "none")

    if send_type == "scheduled" and scheduled_at:
        await db.db.email_campaigns.update_one(
            {"_id": ObjectId(id)},
            {"$set": {"status": "scheduled", "scheduled_at": scheduled_at, "repeat_interval": repeat_interval}}
        )
        return {
            "status": "scheduled",
            "message": f"Campaign successfully scheduled for {scheduled_at} (Cadence: {repeat_interval})."
        }

    await db.db.email_campaigns.update_one(
        {"_id": ObjectId(id)},
        {"$set": {"status": "queued"}}
    )

    background_tasks.add_task(execute_bulk_campaign, id)
    return {"status": "queued", "message": f"Campaign queued with {len(c.get('recipients', []))} recipients."}
