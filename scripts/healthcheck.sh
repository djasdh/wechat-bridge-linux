#!/usr/bin/env bash
# scripts/healthcheck.sh — 检查 Bridge 状态
set -e

BRIDGE_URL="${1:-http://127.0.0.1:18400}"
DISPLAY="${WECHAT_DISPLAY:-:99}"

echo "=== wechat-bridge-linux Health Check ==="
echo ""

# 1. 检查 Xvfb
echo -n "[1] Xvfb ($DISPLAY): "
if xdpyinfo -display "$DISPLAY" &>/dev/null; then
    echo "✅ Running"
else
    echo "❌ Not running"
fi

# 2. 检查微信窗口
echo -n "[2] WeChat window: "
WID=$(xdotool search --name "微信" 2>/dev/null | head -1)
if [ -n "$WID" ]; then
    echo "✅ Window ID=$WID"
else
    echo "❌ Not found"
fi

# 3. 检查 HTTP API
echo -n "[3] Bridge API: "
HEALTH=$(curl -sf "$BRIDGE_URL/health" 2>/dev/null) && \
    echo "✅ $HEALTH" || echo "❌ Not reachable"

# 4. 检查 AT-SPI2
echo -n "[4] AT-SPI2: "
python3 -c "from gi.repository import Atspi; d=Atspi.get_desktop(0); print(f'✅ {d.get_child_count()} apps')" 2>/dev/null || \
    echo "❌ Not available"

echo ""
echo "=== Done ==="
