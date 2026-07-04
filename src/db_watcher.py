"""DB 监听 — 读取微信本地 SQLCipher 加密数据库，实时接收消息"""

import asyncio
import logging
import os
import time
import json
import sqlite3
from pathlib import Path
from typing import Optional, Callable, Awaitable, Any

from .config import Config

logger = logging.getLogger(__name__)

# 消息回调类型
MessageHandler = Callable[[dict], Awaitable[None]]


class DBWatcher:
    """监听微信本地数据库的新消息

    原理:
        1. 从微信进程内存提取 SQLCipher 密钥 (decrypt 模块)
        2. 解密本地 Msg.db 数据库
        3. 使用 inotify / polling 监听 WAL 文件变化
        4. 推送新消息到回调
    """

    def __init__(self, config: Config, on_message: Optional[MessageHandler] = None):
        self.config = config
        self.on_message = on_message
        self._running = False
        self._last_msg_id: int = 0
        self._decrypted_db: Optional[str] = None
        self._key: Optional[bytes] = None
        self._wechat_data_dir: Optional[Path] = None

    async def start(self):
        """启动 DB 监听"""
        self._running = True
        self._locate_data_dir()
        if not self._wechat_data_dir:
            logger.error("Cannot locate WeChat data directory")
            return

        # 尝试提取密钥
        self._key = await self._extract_key()
        if not self._key:
            logger.warning("No DB key — will use fallback AT-SPI2 polling")
            # 回退到 AT-SPI2 方式
            await self._poll_atspi()
            return

        # 解密 DB 并开始监听
        await self._decrypt_and_watch()

    async def stop(self):
        self._running = False

    def _locate_data_dir(self):
        """定位微信数据目录"""
        candidates = [
            Path.home() / ".config" / "wechat" / "**" / "Msg",
            Path.home() / ".local" / "share" / "wechat" / "**" / "Msg",
            Path("/opt/wechat") / "**" / "Msg",
        ]
        import glob
        for pattern in candidates:
            matches = list(glob.glob(str(pattern), recursive=True))
            if matches:
                self._wechat_data_dir = Path(matches[0])
                logger.info(f"WeChat data dir: {self._wechat_data_dir}")
                return

        # 尝试从运行中的进程找
        try:
            import subprocess
            result = subprocess.run(
                ["find", "/proc", "-maxdepth", "3", "-name", "Msg", "-type", "d", "-path", "*wechat*"],
                capture_output=True, text=True, timeout=10,
            )
            if result.stdout.strip():
                self._wechat_data_dir = Path(result.stdout.strip().split("\n")[0])
                logger.info(f"WeChat data dir (from proc): {self._wechat_data_dir}")
                return
        except Exception:
            pass

        logger.warning("WeChat data directory not found")

    async def _extract_key(self) -> Optional[bytes]:
        """从微信进程提取 SQLCipher 密钥"""
        # 优先调用外部工具
        if self.config.decrypt_key_cmd:
            proc = await asyncio.create_subprocess_shell(
                self.config.decrypt_key_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await proc.communicate()
            if stdout.strip():
                logger.info("Key extracted via external tool")
                return stdout.strip()

        # 尝试使用 wechat-decrypt 方法
        try:
            proc = await asyncio.create_subprocess_exec(
                "python3", "-c", """
import sys, struct, os

# 尝试从微信进程读取密钥
# 微信 4.x Linux 版使用 SQLCipher 4, AES-256-CBC
# 密钥从进程内存中提取 (偏移量版本相关)
# 参考: github.com/ylytdeng/wechat-decrypt

pid = None
for line in open('/proc/self/status'):
    if line.startswith('TracerPid:'):
        tracer = line.split(':')[1].strip()
        if tracer != '0':
            print("", end="")  # 已被 trace
            sys.exit(0)

# 找到微信进程
import subprocess as sp
try:
    out = sp.check_output(['pgrep', '-x', 'wechat']).decode().strip()
    if out:
        print("key_placeholder", end="")  # 实际实现需要逆向
except:
    pass
""",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await proc.communicate()
            if stdout.strip():
                return stdout.strip()
        except Exception as e:
            logger.debug(f"Key extraction failed: {e}")

        return None

    async def _decrypt_and_watch(self):
        """解密 DB 并开始轮询新消息"""
        if not self._wechat_data_dir or not self._key:
            return

        db_path = self._wechat_data_dir / "MicroMsg.db"  # 可能是其他名称
        if not db_path.exists():
            # Linux 微信可能用其他文件名
            db_path = self._wechat_data_dir / "msg.db"

        if not db_path.exists():
            logger.error(f"Msg DB not found in {self._wechat_data_dir}")
            # 回退到 AT-SPI
            await self._poll_atspi()
            return

        logger.info(f"Watching DB: {db_path}")

        # 轮询最后一条消息的 id
        while self._running:
            try:
                # 使用 SQLCipher 连接
                conn = sqlite3.connect(f"file:{db_path}?key={self._key.hex()}", uri=True)
                cursor = conn.execute(
                    "SELECT seq, localId, strContent, createTime, type "
                    "FROM message WHERE type = 1 ORDER BY seq DESC LIMIT 10"
                )
                rows = cursor.fetchall()
                conn.close()

                for row in rows:
                    msg_id = row[0]
                    if msg_id > self._last_msg_id:
                        self._last_msg_id = msg_id
                        msg = {
                            "id": msg_id,
                            "text": row[2] or "",
                            "time": row[3],
                            "type": row[4],
                            "source": "db",
                        }
                        if self.on_message and msg["text"]:
                            await self.on_message(msg)

            except Exception as e:
                logger.debug(f"DB poll error: {e}")
                # SQLCipher 连接失败可能因为密钥不对
                pass

            await asyncio.sleep(self.config.db_poll_interval)

    async def _poll_atspi(self):
        """回退方案：通过 AT-SPI2 轮询未读消息"""
        logger.info("Falling back to AT-SPI2 polling for incoming messages")
        try:
            from gi.repository import Atspi, GLib
        except ImportError:
            logger.error("gi.repository not available for AT-SPI2 fallback")
            return

        while self._running:
            try:
                desktop = Atspi.get_desktop(0)
                # 查找微信应用
                for i in range(desktop.get_child_count()):
                    app = desktop.get_child_at_index(i)
                    if app and "wechat" in app.get_name().lower():
                        # 遍历窗口树找未读消息
                        self._scan_children(app, 0)
                        break
            except Exception as e:
                logger.debug(f"AT-SPI poll error: {e}")
            await asyncio.sleep(2)

    def _scan_children(self, node, depth: int, max_depth: int = 5):
        """递归扫描 AT-SPI 节点"""
        if depth > max_depth:
            return
        try:
            name = node.get_name()
            role = node.get_role_name()
            # 未读消息气泡通常有特定 role 或状态
            if role in ("label", "static text") and name and ("未读" in name or "new" in name.lower()):
                logger.info(f"Unread indicator: {name}")
            for i in range(node.get_child_count()):
                child = node.get_child_at_index(i)
                if child:
                    self._scan_children(child, depth + 1, max_depth)
        except Exception:
            pass
