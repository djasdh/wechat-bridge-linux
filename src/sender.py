"""AT-SPI2 消息发送 — 通过 Linux 无障碍接口操控微信 GUI"""

import asyncio
import logging
import subprocess
import time
from typing import Optional, List

from .config import Config

logger = logging.getLogger(__name__)


class AtspiSender:
    """通过 AT-SPI2 辅助功能接口 + xdotool 发送微信消息

    原理:
        1. 通过 AT-SPI 无障碍树找到微信窗口
        2. 定位到聊天输入框 (role=entry 或 paragraph)
        3. 使用 Atspi.set_text_contents() 填入文字
        4. 模拟键盘回车触发发送
    """

    def __init__(self, config: Config):
        self.config = config
        self._atspi_available = False
        self._check_atspi()

    def _check_atspi(self):
        """检查 AT-SPI2 是否可用"""
        try:
            from gi.repository import Atspi
            desktop = Atspi.get_desktop(0)
            if desktop.get_child_count() >= 0:
                self._atspi_available = True
                logger.info("AT-SPI2 available")
        except Exception as e:
            logger.warning(f"AT-SPI2 not available: {e}")
            self._atspi_available = False

    async def send_text(self, wxid: str, text: str) -> dict:
        """发送文本消息

        Args:
            wxid: 目标联系人 wxid 或昵称
            text: 消息内容

        Returns:
            {"status": "delivered"|"failed", "wxid": str, "error": str}
        """
        if not self._atspi_available:
            return await self._send_fallback(wxid, text)

        try:
            # 1. 通过 AT-SPI 找到输入框并填入文字
            success = await self._atspi_type_text(text)
            if not success:
                return await self._send_fallback(wxid, text)

            # 2. 回车发送
            await self._press_enter()

            logger.info(f"Sent via AT-SPI2: {text[:50]}...")
            return {"status": "delivered", "wxid": wxid, "method": "atspi"}

        except Exception as e:
            logger.error(f"AT-SPI2 send failed: {e}")
            return await self._send_fallback(wxid, text)

    async def _atspi_type_text(self, text: str) -> bool:
        """使用 AT-SPI 在微信输入框中填入文字"""
        try:
            from gi.repository import Atspi

            desktop = Atspi.get_desktop(0)
            wechat_app = self._find_wechat_app(desktop)
            if not wechat_app:
                logger.warning("WeChat app not found in AT-SPI tree")
                return False

            # 找输入框（通常 role=entry 或 paragraph）
            input_area = self._find_input_area(wechat_app)
            if not input_area:
                logger.warning("Input area not found")
                return False

            # 使用 AT-SPI 设置文本
            # 注意: 需要 AT-SPI2 的 Text 接口
            try:
                text_iface = input_area.query_text()
                text_iface.set_text_contents(text)
                return True
            except Exception:
                # 回退到 xdotool
                return await self._xdotool_type(text)

        except Exception as e:
            logger.debug(f"AT-SPI type failed: {e}")
            return False

    def _find_wechat_app(self, desktop) -> Optional[object]:
        """在 AT-SPI 桌面树中查找微信应用"""
        try:
            for i in range(desktop.get_child_count()):
                app = desktop.get_child_at_index(i)
                if app:
                    name = app.get_name().lower()
                    if "wechat" in name or "微信" in name:
                        return app
        except Exception:
            pass
        return None

    def _find_input_area(self, app, max_depth: int = 8) -> Optional[object]:
        """递归查找消息输入框"""
        try:
            role = app.get_role_name().lower()
            name = app.get_name().lower()

            # 输入框特征：role=entry 或 paragraph + 包含占位提示
            if role in ("entry", "paragraph", "text"):
                if any(kw in name for kw in ["输入", "消息", "message", "chat", "type"]):
                    return app
                # 检查是否有子文本
                try:
                    ti = app.query_text()
                    if ti and ti.get_character_count() >= 0:
                        return app
                except Exception:
                    pass

            for i in range(app.get_child_count()):
                child = app.get_child_at_index(i)
                if child:
                    result = self._find_input_area(child, max_depth - 1)
                    if result:
                        return result
        except Exception:
            pass
        return None

    async def _xdotool_type(self, text: str) -> bool:
        """使用 xdotool 作为 AT-SPI 的 fallback"""
        display = self.config.xvfb_display
        env = {**subprocess.os.environ, "DISPLAY": display}

        try:
            # 1. 找到微信窗口并聚焦
            result = subprocess.run(
                ["xdotool", "search", "--name", "微信", "windowactivate", "--sync"],
                capture_output=True, text=True, timeout=5, env=env,
            )
            if not result.stdout.strip():
                return False

            window_id = result.stdout.strip().split("\n")[0]

            # 2. 点击输入框区域
            subprocess.run(
                ["xdotool", "windowfocus", "--sync", window_id],
                capture_output=True, timeout=5, env=env,
            )

            # 3. 输入文字 (处理中文)
            # 使用 xdotool type 或 clip + ctrl+v
            escaped = text.replace('"', '\\"')
            type_result = subprocess.run(
                ["xdotool", "type", "--window", window_id, "--delay", "10", escaped],
                capture_output=True, timeout=30, env=env,
            )
            return type_result.returncode == 0

        except Exception as e:
            logger.debug(f"xdotool type failed: {e}")
            return False

    async def _press_enter(self):
        """模拟回车发送"""
        display = self.config.xvfb_display
        env = {**subprocess.os.environ, "DISPLAY": display}
        try:
            subprocess.run(
                ["xdotool", "key", "--delay", "50", "Return"],
                capture_output=True, timeout=5, env=env,
            )
        except Exception:
            pass

    async def _send_fallback(self, wxid: str, text: str) -> dict:
        """终极回退：通过 xdotool 纯键盘操作"""
        logger.info("Fallback: xdotool clipboard send")
        display = self.config.xvfb_display
        env = {**subprocess.os.environ, "DISPLAY": display}

        try:
            # 1. 复制文本到剪贴板
            clip = subprocess.Popen(
                ["xclip", "-selection", "clipboard"],
                stdin=subprocess.PIPE, env=env,
            )
            clip.communicate(text.encode("utf-8"), timeout=5)

            # 2. 聚焦微信窗口
            subprocess.run(
                ["xdotool", "search", "--name", "微信",
                 "windowactivate", "--sync"],
                capture_output=True, timeout=5, env=env,
            )
            await asyncio.sleep(0.3)

            # 3. Ctrl+V 粘贴
            subprocess.run(
                ["xdotool", "key", "--delay", "50",
                 "ctrl+v", "Return"],
                capture_output=True, timeout=5, env=env,
            )

            logger.info(f"Sent via xdotool fallback: {text[:50]}...")
            return {"status": "delivered", "wxid": wxid, "method": "xdotool"}

        except Exception as e:
            logger.error(f"Fallback send failed: {e}")
            return {"status": "failed", "wxid": wxid, "error": str(e)}

    async def get_contacts(self) -> List[dict]:
        """获取联系人列表 (通过 AT-SPI 读取界面)"""
        # 简化实现 — 全量联系人通过 DB 读取更可靠
        # 这里作为 AT-SPI 方式的占位
        return []

    async def get_unread_count(self) -> int:
        """获取未读消息数"""
        try:
            from gi.repository import Atspi
            desktop = Atspi.get_desktop(0)
            app = self._find_wechat_app(desktop)
            if app:
                # 在 AT-SPI 树中查找未读标记
                return self._count_unread(app)
        except Exception:
            pass
        return 0

    def _count_unread(self, node, depth: int = 0, max_depth: int = 6) -> int:
        """递归统计未读"""
        count = 0
        if depth > max_depth:
            return 0
        try:
            name = node.get_name()
            if name and ("未读" in name or "[未读]" in name):
                # 尝试解析数字
                import re
                nums = re.findall(r'\d+', name)
                if nums:
                    count += int(nums[0])
            for i in range(node.get_child_count()):
                child = node.get_child_at_index(i)
                if child:
                    count += self._count_unread(child, depth + 1, max_depth)
        except Exception:
            pass
        return count
