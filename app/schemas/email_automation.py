from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List, Dict, Any
from datetime import datetime

class EmailConfigBase(BaseModel):
    name: str  # e.g. "Primary Gmail SMTP", "Marketing SendGrid"
    provider: str = "smtp"  # "smtp", "resend", "sendgrid"
    is_default: bool = False
    from_name: str
    from_email: EmailStr
    reply_to: Optional[EmailStr] = None
    smtp_host: Optional[str] = "smtp.gmail.com"
    smtp_port: Optional[int] = 587
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    smtp_security: str = "tls"  # "tls", "ssl", "none"
    api_key: Optional[str] = None
    domain: Optional[str] = None  # For Mailgun / custom API domains

class EmailConfigCreate(EmailConfigBase):
    workspace_id: str

class EmailConfigUpdate(BaseModel):
    name: Optional[str] = None
    provider: Optional[str] = None
    is_default: Optional[bool] = None
    from_name: Optional[str] = None
    from_email: Optional[EmailStr] = None
    reply_to: Optional[EmailStr] = None
    smtp_host: Optional[str] = None
    smtp_port: Optional[int] = None
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    smtp_security: Optional[str] = None
    api_key: Optional[str] = None
    domain: Optional[str] = None

class EmailConfigTestRequest(BaseModel):
    test_recipient: EmailStr

class EmailRecipientBase(BaseModel):
    name: str
    email: EmailStr
    company: Optional[str] = None
    phone: Optional[str] = None
    group: str = "General"  # Audience segment/group name
    tags: Optional[List[str]] = []
    custom_fields: Optional[Dict[str, Any]] = {}

class EmailRecipientCreate(EmailRecipientBase):
    workspace_id: str

class EmailRecipientUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[EmailStr] = None
    company: Optional[str] = None
    phone: Optional[str] = None
    group: Optional[str] = None
    tags: Optional[List[str]] = None
    custom_fields: Optional[Dict[str, Any]] = None

class EmailRecipientBulkItem(EmailRecipientBase):
    group: Optional[str] = None

class EmailRecipientBulkImport(BaseModel):
    workspace_id: str
    group: Optional[str] = "General"
    recipients: List[EmailRecipientBulkItem]

class MoveGroupRequest(BaseModel):
    target_group: str

class CampaignRecipientItem(BaseModel):
    email: EmailStr
    name: Optional[str] = ""
    company: Optional[str] = ""
    group: Optional[str] = "General"
    invoice_id: Optional[str] = None
    custom_fields: Optional[Dict[str, Any]] = {}
    status: str = "pending"  # "pending", "sent", "failed"
    error: Optional[str] = None
    sent_at: Optional[datetime] = None

class EmailCampaignBase(BaseModel):
    title: str
    sender_config_id: str
    subject: str
    body_type: str = "html"  # "html", "plain", "template"
    body_content: str
    attached_invoice_ids: Optional[List[str]] = []
    attached_asset_ids: Optional[List[str]] = []
    recipients: List[CampaignRecipientItem] = []
    send_type: str = "immediate"  # "immediate", "scheduled"
    scheduled_at: Optional[str] = None  # ISO datetime string (e.g. 2026-12-01T10:00)
    repeat_interval: str = "none"  # "none", "daily", "weekly", "monthly", "yearly"

class EmailCampaignCreate(EmailCampaignBase):
    workspace_id: str

class EmailCampaignUpdate(BaseModel):
    title: Optional[str] = None
    sender_config_id: Optional[str] = None
    subject: Optional[str] = None
    body_content: Optional[str] = None
    attached_invoice_ids: Optional[List[str]] = None
    attached_asset_ids: Optional[List[str]] = None
    recipients: Optional[List[CampaignRecipientItem]] = None
    send_type: Optional[str] = None
    scheduled_at: Optional[str] = None
    repeat_interval: Optional[str] = None

class EmailCampaignSendRequest(BaseModel):
    override_sender_config_id: Optional[str] = None
