#!/bin/bash
# 一键启动前后端服务

echo "🚀 启动YOLO检测系统 - 完整版"
echo "=" * 50

set -euo pipefail
export ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"

# 检查环境
echo "🔍 检查运行环境..."

# 检查Python
if ! command -v python &> /dev/null; then
    echo "❌ Python未安装，请先安装Python 3.12+"
    exit 1
fi

# 检查Node.js
if ! command -v node &> /dev/null; then
    echo "❌ Node.js未安装，请先安装Node.js 22+"
    exit 1
fi

echo "✅ 环境检查通过"

# 获取脚本目录
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo "📁 项目目录: $PROJECT_DIR"

# 启动后端
echo ""
echo "🔧 启动后端API服务..."
cd "$PROJECT_DIR/backend"

# 安装后端依赖
if [ -f "requirements.txt" ]; then
    echo "📦 检查后端依赖..."
    pip install --require-hashes -r requirements.txt
fi

# 创建必要目录
mkdir -p datasets models exports temp static/results runs state

# 后台启动API服务
python start_api.py &
BACKEND_PID=$!
python compute_worker.py &
WORKER_PID=$!

echo "✅ 后端API服务已启动 (PID: $BACKEND_PID)"
echo "📊 API文档: http://localhost:8000/docs"

# 等待后端启动
echo "⏳ 等待后端服务启动..."
sleep 5

# 检查后端状态
if curl -s "http://localhost:8000/health" > /dev/null 2>&1; then
    echo "✅ 后端服务启动成功"
else
    echo "⚠️  后端服务可能还在启动中..."
fi

# 启动前端
echo ""
echo "🎨 启动前端服务..."
cd "$PROJECT_DIR/frontend"

# 安装前端依赖
if [ ! -d "node_modules" ]; then
    echo "📦 安装前端依赖..."
    npm install
fi

# 前台启动前端服务（这样可以看到日志）
echo "✅ 前端服务启动中..."
echo "📱 前端地址: http://localhost:3000"
echo ""
echo "🎉 系统启动完成！"
echo "💡 使用Ctrl+C停止所有服务"
echo ""

# 设置信号处理，确保停止时清理进程
cleanup() {
    echo ""
    echo "🛑 正在停止服务..."
    kill "$BACKEND_PID" "$WORKER_PID" 2>/dev/null || true
    echo "✅ 所有服务已停止"
    exit 0
}

trap cleanup SIGINT SIGTERM

# 启动前端（前台运行）
npm run dev

# 如果前端退出，清理后端
cleanup

