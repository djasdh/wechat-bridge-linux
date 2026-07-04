"""HTTP API — 兼容 wechat-bridge 协议的 REST + SSE 接口"""

import asyncio
import json
import logging
import time
from typing import Optional, Set, Callable, Awaitable

from aiohttp import web

from .bridge import Bridge

logger = logging.getLogger(__name__)

# 消息回调类型
MessageHandler = Callable[[dict], Awaitable[None]]


class ApiServer:
    """HTTP API 服务，对接 Hermes Gateway 的 weixin 平台"""

    def __init__(self, bridge: Bridge, host: str = "127.0.0.1", port: int = 18400):
        self.bridge = bridge
        self.host = host
        self.port = port
        self.app = web.Application()
        self._sse_clients: Set[web.StreamResponse] = set()
        self._setup_routes()
        self._runner: Optional[web.AppRunner] = None

        # 注册消息回调 → SSE 广播
        self.bridge.on_message(self._broadcast_message)

    def _setup_routes(self):
        self.app.router.add_get("/health", self._handle_health)
        self.app.router.add_get("/messages/stream", self._handle_sse)
        self.app.router.add_post("/send", self._handle_send)
        self.app.router.add_get("/contacts", self._handle_contacts)
        self.app.router.add_get("/chats", self._handle_chats)
        self.app.router.add_get("/unread", self._handle_unread)

    async def start(self):
        """启动 HTTP 服务"""
        self._runner = web.AppRunner(self.app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, self.host, self.port)
        await site.start()
        logger.info(f"API server running at http://{self.host}:{self.port}")

    async def stop(self):
        """停止 HTTP 服务"""
        if self._runner:
            await self._runner.cleanup()
        for client in self._sse_clients:
            await client.write_eof()

    # ── SSE 广播 ──

    async def _broadcast_message(self, msg: dict):
        """向所有 SSE 客户端广播新消息"""
        data = json.dumps(msg, ensure_ascii=False)
        dead = set()
        for client in self._sse_clients:
            try:
                await client.write(f"data: {data}\n\n".encode())
            except Exception:
                dead.add(client)
        self._sse_clients -= dead

    # ── 路由处理 ──

    async def _handle_health(self, request: web.Request) -> web.Response:
        """健康检查"""
        status = {
            "status": "ok",
            "wechat_alive": self.bridge.is_wechat_alive(),
            "uptime": getattr(self.bridge, "_start_time", time.time()),
        }
        return web.json_response(status)

    async def _handle_sse(self, request: web.Request) -> web.StreamResponse:
        """SSE 消息流"""
        response = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "text/event-stream",
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Access-Control-Allow-Origin": "*",
            },
        )
        await response.prepare(request)
        self._sse_clients.add(response)
        logger.info("SSE client connected")

        try:
            # 保持连接直到断开
            while True:
                await asyncio.sleep(30)
                # 心跳
                try:
                    await response.write(f": heartbeat\n\n".encode())
                except Exception:
                    break
        except (ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            self._sse_clients.discard(response)
            logger.info("SSE client disconnected")
        return response

    async def _handle_send(self, request: web.Request) -> web.Response:
        """发送消息"""
        try:
            data = await request.json()
        except json.JSONDecodeError:
            return web.json_response({"error": "invalid_json", "message": "Invalid JSON"}, status=400)

        wxid = data.get("wxid") or data.get("to")
        text = data.get("text")

        if not wxid or not text:
            return web.json_response(
                {"error": "missing_fields", "message": "wxid and text are required"},
                status=400,
            )

        result = await self.bridge.send_message(wxid, text)
        return web.json_response(result)

    async def _handle_contacts(self, request: web.Request) -> web.Response:
        """联系人列表"""
        limit = int(request.query.get("limit", 20))
        contacts = await self.bridge.get_contacts(limit)
        return web.json_response({"contacts": contacts})

    async def _handle_chats(self, request: web.Request) -> web.Response:
        """最近会话"""
        limit = int(request.query.get("limit", 20))
        chats = await self.bridge.get_chats(limit)
        return web.json_response({"chats": chats})

    async def _handle_unread(self, request: web.Request) -> web.Response:
        """未读消息"""
        count = await self.bridge.get_unread_count()
        return web.json_response({"unread_count": count})
