"""配置管理模块"""

import os
import yaml
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Config:
    # Bridge 服务
    host: str = "127.0.0.1"
    port: int = 18400

    # Xvfb 虚拟显示
    xvfb_display: str = ":99"
    xvfb_resolution: str = "1280x720"

    # 微信相关
    wechat_bin: str = "/opt/wechat/wechat"
    wechat_data_dir: Optional[str] = None  # 自动检测

    # DB 监听
    db_poll_interval: float = 0.5  # 秒
    db_wal_timeout: int = 30  # WAL 等待超时

    # AT-SPI2
    atspi_app_name: str = "wechat"
    atspi_response_timeout: float = 5.0

    # 日志
    log_level: str = "INFO"
    log_file: Optional[str] = None

    # 密钥提取
    decrypt_key_cmd: Optional[str] = None  # 自定义密钥提取脚本

    @classmethod
    def load(cls, path: Optional[str] = None) -> "Config":
        path = path or os.environ.get("WECHAT_BRIDGE_CONFIG")
        if path and Path(path).exists():
            with open(path) as f:
                data = yaml.safe_load(f)
            return cls(**{k: v for k, v in data.items() if hasattr(cls, k)})
        return cls()

    @classmethod
    def from_env(cls) -> "Config":
        """从环境变量覆盖配置"""
        cfg = cls()
        if os.environ.get("WECHAT_BRIDGE_HOST"):
            cfg.host = os.environ["WECHAT_BRIDGE_HOST"]
        if os.environ.get("WECHAT_BRIDGE_PORT"):
            cfg.port = int(os.environ["WECHAT_BRIDGE_PORT"])
        if os.environ.get("WECHAT_DISPLAY"):
            cfg.xvfb_display = os.environ["WECHAT_DISPLAY"]
        if os.environ.get("WECHAT_BIN"):
            cfg.wechat_bin = os.environ["WECHAT_BIN"]
        return cfg

    @property
    def display_env(self) -> dict:
        return {
            "DISPLAY": self.xvfb_display,
            "QT_ACCESSIBILITY": "1",
            "GTK_MODULES": "gail:atk-bridge",
            "QT_QUICK_BACKEND": "software",
            "QMLSCENE_DEVICE": "softwarecontext",
            "LIBGL_ALWAYS_SOFTWARE": "1",
        }

    @property
    def home(self) -> Path:
        return Path.home() / ".config" / "wechat-bridge-linux"
