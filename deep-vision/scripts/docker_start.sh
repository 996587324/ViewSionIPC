#!/bin/bash
# Docker一键部署脚本

echo "🐳 YOLO检测系统 - Docker一键部署"
echo "=" * 50

# 检查Docker环境
echo "🔍 检查Docker环境..."

if ! command -v docker &> /dev/null; then
    echo "❌ Docker未安装，请先安装Docker"
    exit 1
fi

if ! command -v docker-compose &> /dev/null; then
    echo "❌ Docker Compose未安装，请先安装Docker Compose"
    exit 1
fi

# 检查Docker服务状态
if ! docker info &> /dev/null; then
    echo "❌ Docker服务未启动，请先启动Docker"
    exit 1
fi

echo "✅ Docker环境检查通过"

# 进入项目目录
cd "$(dirname "$0")/.."

# 创建数据目录
echo "📁 创建数据持久化目录..."
mkdir -p data/{datasets,exports,runs,static}

# 停止现有容器（如果存在）
echo "🛑 停止现有容器..."
docker-compose down 2>/dev/null || true

# 构建镜像
echo "🔨 构建Docker镜像..."
docker-compose build

if [ $? -ne 0 ]; then
    echo "❌ 镜像构建失败"
    exit 1
fi

echo "✅ 镜像构建完成"

# 启动服务
echo "🚀 启动服务容器..."
docker-compose up -d

if [ $? -ne 0 ]; then
    echo "❌ 容器启动失败"
    exit 1
fi

echo "✅ 容器启动完成"

# 等待服务启动
echo "⏳ 等待服务启动..."
sleep 15

# 检查服务状态
echo "🔍 检查服务状态..."

# 检查后端
if curl -s "http://localhost:8000/health" > /dev/null; then
    echo "✅ 后端API服务正常"
else
    echo "⚠️  后端API服务可能还在启动中..."
fi

# 检查前端
if curl -s "http://localhost:3000" > /dev/null; then
    echo "✅ 前端Web服务正常"
else
    echo "⚠️  前端Web服务可能还在启动中..."
fi

# 显示容器状态
echo ""
echo "📊 容器状态:"
docker-compose ps

echo ""
echo "🎉 Docker部署完成！"
echo ""
echo "🌐 访问地址:"
echo "  • 前端界面: http://localhost:3000"
echo "  • 后端API: http://localhost:8000"
echo "  • API文档: http://localhost:8000/docs"
echo ""
echo "🔧 管理命令:"
echo "  • 查看日志: docker-compose logs -f"
echo "  • 停止服务: docker-compose down"
echo "  • 重启服务: docker-compose restart"
echo "  • 查看状态: docker-compose ps"
echo ""
echo "💾 数据持久化:"
echo "  • 数据集: ./data/datasets"
echo "  • 训练结果: ./data/runs"
echo "  • 导出文件: ./data/exports"
echo ""
echo "🎊 系统已就绪，开始使用吧！"

