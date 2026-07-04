#!/usr/bin/env bash
# scripts/start-wechat.sh — 在 Xvfb 中启动官方 Linux 微信
set -e

DISPLAY="${WECHAT_DISPLAY:-:99}"
WECHAT_BIN="${WECHAT_BIN:-/opt/wechat/wechat}"

# 1. 启动 Xvfb（如果未运行）
if ! xdpyinfo -display "$DISPLAY" &>/dev/null; then
    echo "Starting Xvfb on $DISPLAY..."
    Xvfb "$DISPLAY" -screen 0 1280x720 -ac +extension GLX +extension RENDER +extension RANDR &
    sleep 1
fi

# 2. 启动微信
echo "Starting WeChat..."
export QT_ACCESSIBILITY=1
export GTK_MODULES=gail:atk-bridge
export QT_QUICK_BACKEND=software
export QMLSCENE_DEVICE=softwarecontext
export LIBGL_ALWAYS_SOFTWARE=1

if command -v flatpak &>/dev/null && flatpak list | grep -q com.tencent.WeChat; then
    flatpak run com.tencent.WeChat &
elif [ -f "$WECHAT_BIN" ]; then
    "$WECHAT_BIN" &
elif command -v wechat &>/dev/null; then
    wechat &
else
    echo "ERROR: WeChat binary not found at $WECHAT_BIN"
    echo "Download from https://linux.weixin.qq.com/"
    exit 1
fi

echo "WeChat started on $DISPLAY"
echo "Use xdotool search --name 微信 to verify"
