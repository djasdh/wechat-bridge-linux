"""入口模块 — 启动 Bridge + HTTP API"""

import asyncio
import logging
import sys

from .config import Config
from .bridge import Bridge
from .api import ApiServer


def setup_logging(level: str = "INFO"):
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )


async def main():
    # 加载配置
    config = Config.load()
    config = Config.from_env()  # 环境变量覆盖

    setup_logging(config.log_level)
    log = logging.getLogger("main")
    log.info(f"wechat-bridge-linux v{__import__('src').__version__}")

    # 初始化 Bridge
    bridge = Bridge(config)

    # 初始化 HTTP API
    api = ApiServer(bridge, host=config.host, port=config.port)

    try:
        # 并行启动 Bridge + API
        await asyncio.gather(
            bridge.start(),
            api.start(),
        )

        log.info(f"Bridge ready at http://{config.host}:{config.port}")
        log.info(f"SSE stream at http://{config.host}:{config.port}/messages/stream")
        log.info("Send SIGINT/SIGTERM to stop")

        # 保持运行
        while True:
            await asyncio.sleep(3600)

    except asyncio.CancelledError:
        pass
    finally:
        log.info("Shutting down...")
        await api.stop()
        await bridge.stop()


def run():
    """CLI 入口"""
    asyncio.run(main())


if __name__ == "__main__":
    run()
