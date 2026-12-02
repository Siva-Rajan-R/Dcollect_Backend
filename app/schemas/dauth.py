from typing import Optional
from pydantic import BaseModel

class DAuthCallbackRequest(BaseModel):
    token_id: Optional[str] = None
    code: Optional[str] = None
    redirect_uri: Optional[str] = None
    state: Optional[str] = None

class DAuthUrlResponse(BaseModel):
    url: str
