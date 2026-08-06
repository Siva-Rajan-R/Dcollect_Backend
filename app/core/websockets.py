import json
from typing import Dict, List
from fastapi import WebSocket

class ConnectionManager:
    """
    Manages active WebSocket connections grouped by workspace_id.
    Allows real-time broadcast to all connected members of a workspace.
    """
    def __init__(self):
        # Maps workspace_id -> List of WebSockets
        self.active_connections: Dict[str, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, workspace_id: str):
        await websocket.accept()
        if workspace_id not in self.active_connections:
            self.active_connections[workspace_id] = []
        self.active_connections[workspace_id].append(websocket)

    def disconnect(self, websocket: WebSocket, workspace_id: str):
        if workspace_id in self.active_connections:
            if websocket in self.active_connections[workspace_id]:
                self.active_connections[workspace_id].remove(websocket)
            if not self.active_connections[workspace_id]:
                del self.active_connections[workspace_id]

    async def send_personal_message(self, message: dict, websocket: WebSocket):
        await websocket.send_text(json.dumps(message))

    async def broadcast_to_workspace(self, workspace_id: str, message: dict):
        if workspace_id in self.active_connections:
            payload = json.dumps(message)
            disconnected = []
            for connection in self.active_connections[workspace_id]:
                try:
                    await connection.send_text(payload)
                except Exception:
                    disconnected.append(connection)
            # Clean up broken connections
            for conn in disconnected:
                self.disconnect(conn, workspace_id)

ws_manager = ConnectionManager()
