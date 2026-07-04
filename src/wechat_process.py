"""微信进程管理 — Xvfb 启动/保活/健康检查"""

import os
import subprocess
import time
import logging
import signal
from pathlib import Path
from typing import Optional

from .config import Config

logger = logging.getLogger(__name__)


class WechatProcess:
    """管理微信进程和 Xvfb 虚拟显示的生命周期"""

    def __init__(self, config: Config):
        self.config = config
        self.xvfb_proc: Optional[subprocess.Popen] = None
        self.wechat_proc: Optional[subprocess.Popen] = None
        self._running = False

    def start_xvfb(self) -> bool:
        """启动 Xvfb 虚拟显示器"""
        if self._is_display_alive():
            logger.info(f"Display {self.config.xvfb_display} already up")
            return True

        display_num = self.config.xvfb_display.lstrip(":")
        logger.info(f"Starting Xvfb on display {self.config.xvfb_display}...")
        try:
            self.xvfb_proc = subprocess.Popen(
                [
                    "Xvfb", self.config.xvfb_display,
                    "-screen", "0", self.config.xvfb_resolution,
                    "-ac",  # 关闭访问控制
                    "+extension", "GLX",
                    "+extension", "RENDER",
                    "+extension", "RANDR",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            # 等待显示就绪
            for _ in range(20):
                if self._is_display_alive():
                    logger.info(f"Xvfb ready on {self.config.xvfb_display}")
                    return True
                time.sleep(0.3)
            logger.error("Xvfb failed to start")
            return False
        except FileNotFoundError:
            logger.error("Xvfb not found. Install: sudo apt install xvfb")
            return False

    def stop_xvfb(self):
        """停止 Xvfb"""
        if self.xvfb_proc:
            self.xvfb_proc.terminate()
            try:
                self.xvfb_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.xvfb_proc.kill()
            self.xvfb_proc = None

    def start_wechat(self) -> bool:
        """启动微信（必须在 Xvfb 启动后）"""
        if not self._is_display_alive():
            logger.error("Xvfb not running, cannot start WeChat")
            return False

        wechat_bin = self._find_wechat()
        if not wechat_bin:
            return False

        logger.info(f"Starting WeChat ({wechat_bin})...")
        env = {**os.environ, **self.config.display_env}
        try:
            self.wechat_proc = subprocess.Popen(
                [wechat_bin],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            # 等待窗口出现
            for _ in range(30):
                if self._is_window_visible():
                    logger.info("WeChat window detected")
                    return True
                time.sleep(1)
            logger.warning("WeChat started but window not detected yet")
            return True
        except FileNotFoundError:
            logger.error(f"WeChat binary not found at {wechat_bin}")
            return False

    def stop_wechat(self):
        """停止微信"""
        if self.wechat_proc:
            self.wechat_proc.terminate()
            try:
                self.wechat_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.wechat_proc.kill()
            self.wechat_proc = None

    def restart_wechat(self):
        """重启微信"""
        self.stop_wechat()
        time.sleep(2)
        self.start_wechat()

    def is_alive(self) -> bool:
        """微信进程是否存活"""
        if self.wechat_proc and self.wechat_proc.poll() is None:
            return True
        return self._is_window_visible()

    def wait_ready(self, timeout: int = 60) -> bool:
        """等待微信就绪（窗口可见 + AT-SPI 可访问）"""
        start = time.time()
        while time.time() - start < timeout:
            if self.is_alive() and self._is_atspi_accessible():
                logger.info("WeChat ready (window + AT-SPI)")
                return True
            time.sleep(2)
        logger.error("WeChat did not become ready within timeout")
        return False

    # ── 内部方法 ──

    def _is_display_alive(self) -> bool:
        """检查 X 显示是否可用"""
        result = subprocess.run(
            ["xdpyinfo", f"-display", self.config.xvfb_display],
            capture_output=True, timeout=5,
        )
        return result.returncode == 0

    def _find_wechat(self) -> Optional[str]:
        """查找微信可执行文件"""
        candidates = [
            self.config.wechat_bin,
            "/opt/wechat/wechat",
            "/opt/wechat/bin/wechat",
            "/usr/bin/wechat",
            "/snap/bin/wechat",
        ]
        for path in candidates:
            if Path(path).exists():
                return path
        # 尝试 which
        result = subprocess.run(["which", "wechat"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            return result.stdout.strip()
        logger.error("WeChat binary not found. Install from linux.weixin.qq.com")
        return None

    def _is_window_visible(self) -> bool:
        """通过 xdotool 检测微信窗口"""
        result = subprocess.run(
            ["xdotool", "search", "--name", "微信"],
            capture_output=True, text=True, timeout=5,
            env={**os.environ, "DISPLAY": self.config.xvfb_display},
        )
        return bool(result.stdout.strip())

    def _is_atspi_accessible(self) -> bool:
        """通过 AT-SPI 检测微信是否可访问"""
        try:
            from gi.repository import Atspi
            desktop = Atspi.get_desktop(0)
            for i in range(desktop.get_child_count()):
                app = desktop.get_child_at_index(i)
                if app and "wechat" in app.get_name().lower():
                    return True
            return False
        except Exception:
            return False

    def cleanup(self):
        """清理所有进程"""
        self.stop_wechat()
        self.stop_xvfb()
