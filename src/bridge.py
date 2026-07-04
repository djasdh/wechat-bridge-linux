"""Bridge 核心 — 串联所有模块，对外提供统一接口"""

import asyncio
import logging
import time
from typing import Optional, List, Callable, Awaitable

from .config import Config
from .wechat_process import WechatProcess
from .db_watcher import DBWatcher, MessageHandler
from .sender import AtspiSender

logger = logging.getLogger(__name__)


class Bridge:
    """WeChat Bridge 核心

    协调微信进程、DB 监听、AT-SPI2 发送三个模块，
    对外暴露 HTTP API 所需的方法。
    """

    def __init__(self, config: Config):
        self.config = config
        self.wechat_proc = WechatProcess(config)
        self.db_watcher: Optional[DBWatcher] = None
        self.sender: Optional[AtspiSender] = None
        self._message_handlers: list[MessageHandler] = []
        self._start_time = time.time()
        self._running = False

    async def start(self):
        """启动 Bridge"""
        self._running = True
        self._start_time = time.time()

        # 1. 启动 Xvfb
        logger.info("Starting Xvfb...")
        if not self.wechat_proc.start_xvfb():
            logger.error("Failed to start Xvfb")

        # 2. 启动微信
        logger.info("Starting WeChat...")
        if not self.wechat_proc.start_wechat():
            logger.error("Failed to start WeChat")
            # 不阻断，等待用户手动启动

        # 3. 等待就绪
        logger.info("Waiting for WeChat to be ready...")
        await asyncio.get_event_loop().run_in_executor(
            None, self.wechat_proc.wait_ready, 120
        )

        # 4. 初始化 Sender
        logger.info("Initializing AT-SPI2 sender...")
        self.sender = AtspiSender(self.config)

        # 5. 启动 DB 监听
        logger.info("Starting DB watcher...")
        self.db_watcher = DBWatcher(self.config, self._on_incoming_message)
        asyncio.create_task(self.db_watcher.start())

        # 6. 启动保活任务
        asyncio.create_task(self._keepalive())

        logger.info("Bridge started")

    async def stop(self):
        """停止 Bridge"""
        self._running = False
        if self.db_watcher:
            await self.db_watcher.stop()
        self.wechat_proc.cleanup()

    def on_message(self, handler: MessageHandler):
        """注册消息回调"""
        self._message_handlers.append(handler)

    async def send_message(self, wxid: str, text: str) -> dict:
        """发送消息"""
        if not self.sender:
            return {"status": "failed", "wxid": wxid, "error": "sender not initialized"}
        return await self.sender.send_text(wxid, text)

    async def get_contacts(self, limit: int = 20) -> List[dict]:
        """获取联系人"""
        if self.sender:
            return await self.sender.get_contacts()
        return []

    async def get_chats(self, limit: int = 20) -> List[dict]:
        """获取最近会话"""
        # TODO: 从 DB 读取
        return []

    async def get_unread_count(self) -> int:
        """获取未读数"""
        if self.sender:
            return await self.sender.get_unread_count()
        return 0

    def is_wechat_alive(self) -> bool:
        """微信是否存活"""
        return self.wechat_proc.is_alive()

    # ── 内部方法 ──

    async def _on_incoming_message(self, msg: dict):
        """收到新消息，广播给所有处理器"""
        msg["_received_at"] = time.time()
        for handler in self._message_handlers:
            try:
                await handler(msg)
            except Exception as e:
                logger.error(f"Message handler error: {e}")

    async def _keepalive(self):
        """保活循环：检测微信崩溃自动重启"""
        while self._running:
            await asyncio.sleep(30)
            if not self.wechat_proc.is_alive():
                logger.warning("WeChat process died, restarting...")
                self.wechat_proc.restart_wechat()
                await asyncio.get_event_loop().run_in_executor(
                    None, self.wechat_proc.wait_ready, 60
                )
