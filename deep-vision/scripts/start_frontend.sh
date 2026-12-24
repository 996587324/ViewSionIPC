#!/bin/bash
# 启动前端Vue.js服务

echo "🎨 启动YOLO检测系统前端服务..."

# 检查Node.js环境
if ! command -v node &> /dev/null; then
    echo "❌ Node.js未安装，请先安装Node.js 16+"
    exit 1
fi

if ! command -v npm &> /dev/null; then
    echo "❌ npm未安装，请先安装npm"
    exit 1
fi

# 进入前端目录
cd "$(dirname "$0")/../frontend"

# 检查package.json
if [ ! -f "package.json" ]; then
    echo "❌ package.json文件不存在"
    exit 1
fi

# 安装依赖（如果需要）
if [ ! -d "node_modules" ]; then
    echo "📦 安装前端依赖..."
    npm install
fi

# 启动开发服务器
echo "🌐 启动前端开发服务器..."
echo "📱 前端地址: http://localhost:3000"
echo "🔧 后端代理: http://localhost:8000"
echo "按 Ctrl+C 停止服务"
echo ""

npm run dev