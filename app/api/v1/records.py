from typing import Any, List, Optional, Dict
import json
import re
from fastapi import APIRouter, Depends, HTTPException, status
from app.api.deps import get_current_active_user, get_optional_current_user, require_service_permission
from app.schemas.record import RecordCreate, Record, RecordInDB, RecordUpdate, PaginatedRecords
from app.schemas.user import UserInDB
from app.db.mongodb import db
from bson import ObjectId
import math

router = APIRouter()

def transform_text_case(value: Any, text_case: Optional[str]) -> Any:
    if not isinstance(value, str) or not text_case or text_case == "none":
        return value
    if text_case == "uppercase":
        return value.upper()
    if text_case == "lowercase":
        return value.lower()
    if text_case == "capitalize":
        return " ".join(
            word[:1].upper() + word[1:].lower() if word else ""
            for word in value.split(" ")
        )
    return value

async def apply_field_formatting(form_id: str, data: dict) -> dict:
    if not data:
        return data
    fields_cursor = db.db.fields.find({"form_id": form_id})
    fields = await fields_cursor.to_list(length=200)
    formatted = dict(data)
    for f in fields:
        fid = str(f["_id"])
        text_case = (f.get("options") or {}).get("text_case")
        if fid in formatted and text_case and text_case != "none":
            formatted[fid] = transform_text_case(formatted[fid], text_case)
    return formatted

@router.post("/", response_model=Record)
async def create_record(
    *,
    record_in: RecordCreate,
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    """
    Submit a new record for a form.
    """
    form_doc = await db.db.forms.find_one({"_id": ObjectId(record_in.form_id)})
    if not form_doc:
        raise HTTPException(status_code=404, detail="Form not found")

    await require_service_permission(form_doc["workspace_id"], current_user.id, "forms", "write")

    record_data = record_in.dict()
    record_data["data"] = await apply_field_formatting(record_in.form_id, record_data.get("data", {}))

    new_record = RecordInDB(
        **record_data,
        created_by=current_user.id
    )
    result = await db.db.records.insert_one(new_record.dict(by_alias=True, exclude={"id"}))
    created_record = await db.db.records.find_one({"_id": result.inserted_id})
    if created_record and "_id" in created_record:
        created_record["_id"] = str(created_record["_id"])
    return Record(**created_record)

@router.post("/public", response_model=Record)
async def create_public_record(
    *,
    record_in: RecordCreate,
    current_user: Optional[UserInDB] = Depends(get_optional_current_user),
) -> Any:
    """
    Submit a new record for a form. If the form is private, require an authenticated workspace member.
    """
    form_doc = await db.db.forms.find_one({"_id": ObjectId(record_in.form_id)})
    if not form_doc:
        raise HTTPException(status_code=404, detail="Form not found")

    # If form is private, allow only logged-in workspace members
    is_public = form_doc.get("settings", {}).get("is_public", True)
    if not is_public:
        if not current_user:
            raise HTTPException(status_code=403, detail="This form is private and does not accept public responses")
        member = await db.db.members.find_one({
            "workspace_id": form_doc["workspace_id"],
            "user_id": current_user.id
        })
        if not member:
            raise HTTPException(status_code=403, detail="Only workspace members can submit to this private form")

    # Override workspace_id from form_doc just to be safe
    record_data = record_in.dict()
    record_data["workspace_id"] = form_doc["workspace_id"]
    record_data["data"] = await apply_field_formatting(record_in.form_id, record_data.get("data", {}))

    new_record = RecordInDB(
        **record_data,
        created_by=current_user.id if current_user else None
    )
    result = await db.db.records.insert_one(new_record.dict(by_alias=True, exclude={"id"}))
    created_record = await db.db.records.find_one({"_id": result.inserted_id})
    if created_record and "_id" in created_record:
        created_record["_id"] = str(created_record["_id"])
    return Record(**created_record)

@router.get("/form/{form_id}/filter-options")
async def get_record_filter_options(
    form_id: str,
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    """
    Return distinct filled values per field for a form to power dynamic field filters.
    """
    form_doc = await db.db.forms.find_one({"_id": ObjectId(form_id)})
    if not form_doc:
        raise HTTPException(status_code=404, detail="Form not found")
    await require_service_permission(form_doc["workspace_id"], current_user.id, "forms", "read")
    cursor = db.db.records.find({"form_id": form_id}, {"data": 1})
    docs = await cursor.to_list(length=5000)
    options_by_field: Dict[str, set] = {}
    for doc in docs:
        data = doc.get("data") or {}
        for fid, val in data.items():
            if val is None or val == "":
                continue
            str_val = "Yes" if val is True else ("No" if val is False else str(val).strip())
            if str_val:
                options_by_field.setdefault(fid, set()).add(str_val)
    return {
        fid: sorted(list(vals), key=lambda x: x.lower())
        for fid, vals in options_by_field.items()
    }

@router.get("/form/{form_id}", response_model=PaginatedRecords)
async def read_records(
    form_id: str,
    page: int = 1,
    limit: int = 10,
    search: Optional[str] = None,
    filters: Optional[str] = None,
    current_user: UserInDB = Depends(get_current_active_user),
) -> Any:
    """
    Retrieve records for a given form with pagination, search, and field-value filtering.
    """
    from app.core.minio import get_minio_client

    form_doc = await db.db.forms.find_one({"_id": ObjectId(form_id)})
    if not form_doc:
        raise HTTPException(status_code=404, detail="Form not found")
    await require_service_permission(form_doc["workspace_id"], current_user.id, "forms", "read")

    query: Dict[str, Any] = {"form_id": form_id}
    and_clauses: List[Dict[str, Any]] = []

    if filters:
        try:
            parsed_filters = json.loads(filters)
            if isinstance(parsed_filters, dict):
                for fid, filter_val in parsed_filters.items():
                    if filter_val is None or filter_val == "":
                        continue
                    if isinstance(filter_val, list):
                        if len(filter_val) > 0:
                            and_clauses.append({f"data.{fid}": {"$in": filter_val}})
                    else:
                        if filter_val == "Yes":
                            and_clauses.append({f"data.{fid}": {"$in": [True, "Yes", "true"]}})
                        elif filter_val == "No":
                            and_clauses.append({f"data.{fid}": {"$in": [False, "No", "false"]}})
                        else:
                            and_clauses.append({f"data.{fid}": filter_val})
        except Exception:
            pass

    if search and search.strip():
        escaped = re.escape(search.strip())
        fields_cursor = db.db.fields.find({"form_id": form_id}, {"_id": 1})
        form_fields = await fields_cursor.to_list(length=200)
        or_clauses = [
            {f"data.{str(f['_id'])}": {"$regex": escaped, "$options": "i"}}
            for f in form_fields
        ]
        if or_clauses:
            and_clauses.append({"$or": or_clauses})

    if and_clauses:
        query["$and"] = and_clauses

    total = await db.db.records.count_documents(query)
    skip = (page - 1) * limit
    records_cursor = db.db.records.find(query).sort("created_at", -1).skip(skip).limit(limit)
    records = await records_cursor.to_list(length=limit)
    
    items = []
    minio_client = get_minio_client()
    for r in records:
        if "_id" in r:
            r["_id"] = str(r["_id"])
        
        # Query attachments for this record and generate presigned URLs
        r_attachments = {}
        att_cursor = db.db.attachments.find({"record_id": r["_id"]})
        atts = await att_cursor.to_list(length=100)
        for att in atts:
            try:
                url = minio_client.presigned_get_object(
                    bucket_name="dcollect-attachments",
                    object_name=att["minio_path"]
                )
                field_id = att["field_id"]
                if field_id not in r_attachments:
                    r_attachments[field_id] = []
                
                r_attachments[field_id].append({
                    "url": url,
                    "file_name": att["file_name"],
                    "mime_type": att.get("mime_type", "")
                })
            except Exception as e:
                print(f"Error presigning attachment URL: {e}")
        
        r["attachments"] = r_attachments
        items.append(Record(**r))

    pages = math.ceil(total / limit) if total > 0 else 1
    return {
        "items": items,
        "total": total,
        "page": page,
        "limit": limit,
        "pages": pages
    }
