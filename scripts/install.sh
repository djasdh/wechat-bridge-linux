#!/usr/bin/env bash
# scripts/install.sh — wechat-bridge-linux 一键安装脚本
set -e

echo "================================================"
echo " wechat-bridge-linux — 一键安装"
echo "================================================"

# 检查系统
if [ "$(id -u)" -eq 0 ]; then
    SUDO=""
else
    SUDO="sudo"
fi

# 1. 安装系统依赖
echo ""
echo "[1/4] 安装系统依赖..."
$SUDO apt-get update -qq
$SUDO apt-get install -y -qq \
    xvfb \
    at-spi2-core \
    xdotool \
    xclip \
    python3-gi \
    python3-pip \
    python3-aiohttp \
    libatk-bridge2.0-0 \
    libatspi2.0-0

echo "  ✅ 系统依赖安装完成"

# 2. 安装 Python 依赖
echo ""
echo "[2/4] 安装 Python 依赖..."
SCRIPT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
if [ -f "$SCRIPT_DIR/requirements.txt" ]; then
    pip3 install -r "$SCRIPT_DIR/requirements.txt" 2>/dev/null || \
    pip3 install --break-system-packages -r "$SCRIPT_DIR/requirements.txt" 2>/dev/null || \
    echo "  ⚠️  pip install 失败，可在 venv 中手动安装"
fi
echo "  ✅ Python 依赖安装完成"

# 3. 安装微信（如果未安装）
echo ""
echo "[3/4] 检查微信..."
if command -v wechat &>/dev/null || [ -f /opt/wechat/wechat ]; then
    echo "  ✅ 微信已安装"
else
    echo "  ⚠️  未检测到微信，请手动安装:"
    echo "     https://linux.weixin.qq.com/"
    echo ""
    echo "  或使用 Flatpak:"
    echo "     flatpak install flathub com.tencent.WeChat"
fi

# 4. 创建配置目录
echo ""
echo "[4/4] 创建配置..."
CONFIG_DIR="$HOME/.config/wechat-bridge-linux"
mkdir -p "$CONFIG_DIR"
if [ ! -f "$CONFIG_DIR/config.yaml" ]; then
    if [ -f "$SCRIPT_DIR/config.yaml.example" ]; then
        cp "$SCRIPT_DIR/config.yaml.example" "$CONFIG_DIR/config.yaml"
        echo "  ✅ 默认配置已创建: $CONFIG_DIR/config.yaml"
    fi
fi

# 5. 设置 systemd 服务（可选）
echo ""
echo "================================================"
echo " 安装完成！"
echo "================================================"
echo ""
echo "下一步:"
echo "  1. 安装微信: https://linux.weixin.qq.com/"
echo "  2. 启动: bash scripts/start-wechat.sh"
echo "  3. 扫码登录微信"
echo "  4. 启动 bridge: python3 -m src.main"
echo ""
echo "或者一键启动:"
echo "  bash scripts/start-wechat.sh && python3 -m src.main"
