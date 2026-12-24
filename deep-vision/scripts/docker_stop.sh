#!/bin/bash
# Docker服务停止脚本

echo "🛑 停止YOLO检测系统Docker服务"
echo "=" * 40

# 进入项目目录
cd "$(dirname "$0")/.."

# 停止并移除容器
echo "🔄 停止容器..."
docker-compose down

# 可选：清理镜像（取消注释以启用）
# echo "🧹 清理Docker镜像..."
# docker-compose down --rmi all

# 显示清理结果
echo ""
echo "📊 剩余容器:"
docker ps -a --filter "name=yolo-"

echo ""
echo "📊 剩余镜像:"
docker images --filter "reference=yolo*"

echo ""
echo "✅ Docker服务已停止"
echo ""
echo "💡 重新启动命令:"
echo "  ./scripts/docker_start.sh"

