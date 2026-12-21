import asyncio
import json
from typing import Dict, Set
from fastapi import WebSocket
from .config import REDIS_URL

class ConnectionManager:
    def __init__(self):
        # match_id -> set of active WebSockets
        self.active: Dict[str, Set[WebSocket]] = {}
        self.redis = None
        self.pubsub_task = None

    async def init_redis(self):
        """G1: Optional Redis Pub/Sub so multiple server instances fan out together."""
        if not REDIS_URL:
            return
        try:
            import redis.asyncio as aioredis
            self.redis = aioredis.from_url(REDIS_URL, decode_responses=True)
            await self.redis.ping()
            self.pubsub_task = asyncio.create_task(self._listen_redis())
            print("Redis Pub/Sub connected for WebSocket scaling.")
        except Exception as e:
            print(f"Redis unavailable, using in-memory WS hub: {e}")
            self.redis = None

    async def _listen_redis(self):
        pubsub = self.redis.pubsub()
        await pubsub.psubscribe("match:*")
        async for message in pubsub.listen():
            if message.get("type") != "pmessage":
                continue
            channel = message["channel"]  # e.g. "match:demo"
            match_id = channel.split(":", 1)[1]
            data = json.loads(message["data"])
            await self._broadcast_local(match_id, data)

    async def connect(self, match_id: str, websocket: WebSocket):
        self.active.setdefault(match_id, set()).add(websocket)

    def disconnect(self, match_id: str, websocket: WebSocket):
        if match_id in self.active:
            self.active[match_id].discard(websocket)
            if not self.active[match_id]:
                del self.active[match_id]

    async def _broadcast_local(self, match_id: str, payload: dict):
        clients = list(self.active.get(match_id, set()))
        dead = []
        for ws in clients:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(match_id, ws)

    async def broadcast(self, match_id: str, payload: dict):
        """Broadcast to all clients of a match (via Redis if enabled, else local)."""
        if self.redis:
            try:
                await self.redis.publish(f"match:{match_id}", json.dumps(payload))
                return
            except Exception:
                pass
        await self._broadcast_local(match_id, payload)

ws_manager = ConnectionManager()
