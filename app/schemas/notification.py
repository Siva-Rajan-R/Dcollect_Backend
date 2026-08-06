from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from bson import ObjectId

class NotificationBase(BaseModel):
    workspace_id: str
    title: str
    message: str
    type: str = "general" # document_update, member_invite, system, etc.
    link: Optional[str] = None
    sender_name: Optional[str] = None

class NotificationCreate(NotificationBase):
    pass

class NotificationInDB(NotificationBase):
    id: Optional[str] = Field(default=None, alias="_id")
    user_id: Optional[str] = None
    read: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)

class Notification(NotificationBase):
    id: Optional[str] = Field(default=None, alias="_id")
    user_id: Optional[str] = None
    read: bool = False
    created_at: datetime

    class Config:
        populate_by_name = True
        json_encoders = {ObjectId: str}
