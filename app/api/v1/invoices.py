from datetime import datetime
import re
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status, Response
from fastapi.responses import HTMLResponse
from bson import ObjectId

from app.db.mongodb import db
from app.api.deps import get_current_active_user, require_service_permission
from app.schemas.user import UserInDB
from app.schemas.invoice import InvoiceCreate, InvoiceUpdate, InvoiceInDB
from app.core.invoice_templates import render_invoice_html, render_invoice_pdf_async

router = APIRouter()

@router.post("/", response_model=Dict if False else Any)
async def create_invoice(
    invoice_in: InvoiceCreate,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    # Verify workspace membership
    await require_service_permission(invoice_in.workspace_id, current_user.id, "invoices", "write")

    # Enforce unique invoice number within workspace
    clean_inv_num = (invoice_in.invoice_number or "").strip()
    if not clean_inv_num:
        raise HTTPException(status_code=400, detail="Invoice number cannot be empty")
    dup = await db.db.invoices.find_one({
        "workspace_id": invoice_in.workspace_id,
        "invoice_number": {"$regex": f"^{re.escape(clean_inv_num)}$", "$options": "i"}
    })
    if dup:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invoice number '{clean_inv_num}' already exists in this workspace."
        )

    invoice_doc = invoice_in.dict()
    invoice_doc["invoice_number"] = clean_inv_num
    invoice_doc["created_at"] = datetime.utcnow()
    invoice_doc["updated_at"] = datetime.utcnow()
    invoice_doc["created_by"] = current_user.id

    result = await db.db.invoices.insert_one(invoice_doc)
    created = await db.db.invoices.find_one({"_id": result.inserted_id})
    created["id"] = str(created["_id"])
    created["_id"] = str(created["_id"])
    return created


@router.get("/workspace/{workspace_id}")
async def list_workspace_invoices(
    workspace_id: str,
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    await require_service_permission(workspace_id, current_user.id, "invoices", "read")

    query: dict = {"workspace_id": workspace_id}
    if status_filter and status_filter != "all":
        query["status"] = status_filter
    if search:
        query["$or"] = [
            {"invoice_number": {"$regex": search, "$options": "i"}},
            {"title": {"$regex": search, "$options": "i"}},
            {"client_details.name": {"$regex": search, "$options": "i"}},
            {"client_details.company": {"$regex": search, "$options": "i"}},
            {"client_details.email": {"$regex": search, "$options": "i"}}
        ]

    total_count = await db.db.invoices.count_documents(query)
    skip = (page - 1) * limit
    cursor = db.db.invoices.find(query).sort("created_at", -1).skip(skip).limit(limit)
    invoices = []
    
    async for doc in cursor:
        doc["id"] = str(doc["_id"])
        doc["_id"] = str(doc["_id"])
        invoices.append(doc)

    # Compute multi-currency analytics normalized to workspace currency
    RATES_PER_USD = {
        "USD": 1.0,
        "INR": 84.5,
        "EUR": 0.92,
        "GBP": 0.79,
        "CAD": 1.40,
        "AUD": 1.54,
        "JPY": 150.0,
        "AED": 3.67,
        "SGD": 1.34,
    }
    SYMBOL_TO_CODE = {
        "$": "USD",
        "₹": "INR",
        "€": "EUR",
        "£": "GBP",
        "C$": "CAD",
        "A$": "AUD",
        "¥": "JPY",
        "AED": "AED",
        "S$": "SGD",
    }

    base_code = "USD"
    base_symbol = "$"
    try:
        ws = await db.db.workspaces.find_one({"_id": ObjectId(workspace_id)})
        if ws and ws.get("settings", {}).get("currency"):
            base_code = (ws["settings"]["currency"].get("code") or "USD").upper()
            base_symbol = ws["settings"]["currency"].get("symbol") or "$"
    except Exception:
        pass

    def convert_amount(amount: float, from_code: str, to_code: str) -> float:
        if from_code == to_code:
            return amount
        from_rate = RATES_PER_USD.get(from_code, 1.0)
        to_rate = RATES_PER_USD.get(to_code, 1.0)
        return (amount / from_rate) * to_rate

    all_invoices = await db.db.invoices.find({"workspace_id": workspace_id}).to_list(1000)
    total_billed = 0.0
    total_paid = 0.0
    pending_amount = 0.0
    breakdown_map: dict = {}

    for inv in all_invoices:
        amt = float(inv.get("grand_total", 0) or 0)
        inv_sym = inv.get("currency_symbol") or "$"
        inv_code = (inv.get("currency") or SYMBOL_TO_CODE.get(inv_sym, "USD")).upper()
        inv_status = (inv.get("status") or "draft").lower()

        converted = convert_amount(amt, inv_code, base_code)
        total_billed += converted
        if inv_status == "paid":
            total_paid += converted
        elif inv_status in ("sent", "draft", "overdue"):
            pending_amount += converted

        if inv_code not in breakdown_map:
            breakdown_map[inv_code] = {
                "code": inv_code,
                "symbol": inv_sym,
                "billed": 0.0,
                "paid": 0.0,
                "pending": 0.0,
                "count": 0,
            }
        breakdown_map[inv_code]["billed"] += amt
        breakdown_map[inv_code]["count"] += 1
        if inv_status == "paid":
            breakdown_map[inv_code]["paid"] += amt
        elif inv_status in ("sent", "draft", "overdue"):
            breakdown_map[inv_code]["pending"] += amt

    currency_breakdown = list(breakdown_map.values())

    return {
        "items": invoices,
        "total": total_count,
        "page": page,
        "limit": limit,
        "stats": {
            "total_invoices": len(all_invoices),
            "total_billed": round(total_billed, 2),
            "total_paid": round(total_paid, 2),
            "pending_amount": round(pending_amount, 2),
            "has_mixed_currencies": len(currency_breakdown) > 1,
            "base_currency": {"code": base_code, "symbol": base_symbol},
            "currency_breakdown": currency_breakdown,
        }
    }


@router.get("/{id}")
async def get_invoice(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid invoice ID format")
    
    invoice = await db.db.invoices.find_one({"_id": ObjectId(id)})
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")

    await require_service_permission(invoice["workspace_id"], current_user.id, "invoices", "read")

    invoice["id"] = str(invoice["_id"])
    invoice["_id"] = str(invoice["_id"])
    return invoice


@router.get("/{id}/html", response_class=HTMLResponse)
async def get_invoice_html(
    id: str
) -> Any:
    """Public or embeddable printable HTML representation of the invoice."""
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid invoice ID format")
    
    invoice = await db.db.invoices.find_one({"_id": ObjectId(id)})
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")

    invoice["id"] = str(invoice["_id"])
    return HTMLResponse(content=render_invoice_html(invoice))


@router.get("/{id}/pdf")
async def get_invoice_pdf(
    id: str,
    download: bool = Query(False)
) -> Any:
    """Generates and downloads a real, printable PDF document of the invoice."""
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid invoice ID format")
    
    invoice = await db.db.invoices.find_one({"_id": ObjectId(id)})
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")

    invoice["id"] = str(invoice["_id"])
    pdf_bytes = await render_invoice_pdf_async(invoice)
    fname = f"Invoice_{invoice.get('invoice_number', 'document')}.pdf"
    disposition = f'attachment; filename="{fname}"' if download else f'inline; filename="{fname}"'
    
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": disposition,
            "Content-Type": "application/pdf"
        }
    )


@router.put("/{id}")
async def update_invoice(
    id: str,
    invoice_in: InvoiceUpdate,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid invoice ID format")

    invoice = await db.db.invoices.find_one({"_id": ObjectId(id)})
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")

    await require_service_permission(invoice["workspace_id"], current_user.id, "invoices", "write")

    update_data = {k: v for k, v in invoice_in.dict(exclude_unset=True).items() if v is not None}
    if "invoice_number" in update_data:
        clean_inv_num = update_data["invoice_number"].strip()
        if not clean_inv_num:
            raise HTTPException(status_code=400, detail="Invoice number cannot be empty")
        dup = await db.db.invoices.find_one({
            "workspace_id": invoice["workspace_id"],
            "_id": {"$ne": ObjectId(id)},
            "invoice_number": {"$regex": f"^{re.escape(clean_inv_num)}$", "$options": "i"}
        })
        if dup:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invoice number '{clean_inv_num}' already exists in this workspace."
            )
        update_data["invoice_number"] = clean_inv_num

    update_data["updated_at"] = datetime.utcnow()

    await db.db.invoices.update_one({"_id": ObjectId(id)}, {"$set": update_data})
    updated = await db.db.invoices.find_one({"_id": ObjectId(id)})
    updated["id"] = str(updated["_id"])
    updated["_id"] = str(updated["_id"])
    return updated


@router.delete("/{id}")
async def delete_invoice(
    id: str,
    current_user: UserInDB = Depends(get_current_active_user)
) -> Any:
    if not ObjectId.is_valid(id):
        raise HTTPException(status_code=400, detail="Invalid invoice ID format")

    invoice = await db.db.invoices.find_one({"_id": ObjectId(id)})
    if not invoice:
        raise HTTPException(status_code=404, detail="Invoice not found")

    await require_service_permission(invoice["workspace_id"], current_user.id, "invoices", "write")

    await db.db.invoices.delete_one({"_id": ObjectId(id)})
    return {"status": "success", "message": "Invoice deleted successfully"}
