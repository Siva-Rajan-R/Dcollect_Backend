from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.db.mongodb import connect_to_mongo, close_mongo_connection
from app.core.redis import connect_to_redis, close_redis_connection
from app.core.minio import connect_to_minio
from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await connect_to_mongo()
    await connect_to_redis()
    connect_to_minio()
    yield
    # Shutdown
    await close_mongo_connection()
    await close_redis_connection()

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan
)

# Set all CORS enabled origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from app.api.v1.api import api_router
from app.api.v1.contact import router as contact_router
from app.api.v1.notifications import websocket_workspace_endpoint

app.include_router(api_router, prefix=settings.API_V1_STR)
app.include_router(contact_router, prefix="/contact", tags=["contact"])

# Register WebSocket endpoints directly on app to guarantee root dispatch
app.add_api_websocket_route("/api/v1/notifications/ws/workspace/{workspace_id}", websocket_workspace_endpoint)
app.add_api_websocket_route("/notifications/ws/workspace/{workspace_id}", websocket_workspace_endpoint)

from app.api.v1.qrcodes import redirect_qr
app.add_api_route("/qrcodes/r/{short_id}", redirect_qr, methods=["GET"])

from app.api.v1.cards import redirect_card
app.add_api_route("/cards/r/{short_id}", redirect_card, methods=["GET"])

@app.get("/health")
async def health_check():
    return {"status": "ok"}
