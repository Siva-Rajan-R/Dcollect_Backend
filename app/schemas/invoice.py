from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime

class InvoiceLineItem(BaseModel):
    id: Optional[str] = None
    description: str
    quantity: float = 1.0
    unit_price: float = 0.0
    tax_rate: float = 0.0  # Percentage e.g. 18 for 18%
    discount: float = 0.0  # Percentage e.g. 5 for 5%
    total: float = 0.0

class CompanyDetails(BaseModel):
    name: str = "My Company"
    logo_url: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    tax_id: Optional[str] = None  # GST / VAT / Tax ID

class ClientDetails(BaseModel):
    name: str
    company: Optional[str] = None
    logo_url: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None

class PaymentDetails(BaseModel):
    bank_name: Optional[str] = None
    account_name: Optional[str] = None
    account_number: Optional[str] = None
    routing_code: Optional[str] = None  # IFSC / SWIFT / Routing
    upi_id: Optional[str] = None
    payment_link: Optional[str] = None
    notes: Optional[str] = None

class InvoiceBase(BaseModel):
    invoice_number: str
    title: Optional[str] = "Invoice"
    status: str = "draft"  # draft, sent, paid, overdue, cancelled
    issue_date: str
    due_date: str
    currency: str = "USD"
    currency_symbol: str = "$"
    template_id: str = "modern"  # modern, minimal, corporate, creative
    accent_color: str = "#2563eb"
    company_details: CompanyDetails
    client_details: ClientDetails
    items: List[InvoiceLineItem] = []
    subtotal: float = 0.0
    discount_total: float = 0.0
    tax_total: float = 0.0
    shipping: float = 0.0
    grand_total: float = 0.0
    notes: Optional[str] = ""
    terms: Optional[str] = "Payment is due within 15 days of invoice date."
    footer_text: Optional[str] = "Thank you for your business!"
    payment_details: Optional[PaymentDetails] = None

class InvoiceCreate(InvoiceBase):
    workspace_id: str

class InvoiceUpdate(BaseModel):
    invoice_number: Optional[str] = None
    title: Optional[str] = None
    status: Optional[str] = None
    issue_date: Optional[str] = None
    due_date: Optional[str] = None
    currency: Optional[str] = None
    currency_symbol: Optional[str] = None
    template_id: Optional[str] = None
    accent_color: Optional[str] = None
    company_details: Optional[CompanyDetails] = None
    client_details: Optional[ClientDetails] = None
    items: Optional[List[InvoiceLineItem]] = None
    subtotal: Optional[float] = None
    discount_total: Optional[float] = None
    tax_total: Optional[float] = None
    shipping: Optional[float] = None
    grand_total: Optional[float] = None
    notes: Optional[str] = None
    terms: Optional[str] = None
    footer_text: Optional[str] = None
    payment_details: Optional[PaymentDetails] = None

class InvoiceInDB(InvoiceBase):
    id: Optional[str] = Field(default=None, alias="_id")
    workspace_id: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    class Config:
        populate_by_name = True
