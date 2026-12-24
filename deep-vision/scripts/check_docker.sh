#!/bin/bash
# 检查Docker部署配置

echo "🔍 Docker配置检查"
echo "=" * 30

# 进入项目目录
cd "$(dirname "$0")/.."

echo "📁 当前目录: $(pwd)"
echo ""

# 检查Docker环境
echo "🐳 检查Docker环境:"
if command -v docker &> /dev/null; then
    docker --version
    echo "✅ Docker已安装"
else
    echo "❌ Docker未安装"
    exit 1
fi

if command -v docker-compose &> /dev/null; then
    docker-compose --version
    echo "✅ Docker Compose已安装"
else
    echo "❌ Docker Compose未安装"
    exit 1
fi

# 检查Docker服务
if docker info &> /dev/null; then
    echo "✅ Docker服务正在运行"
else
    echo "❌ Docker服务未启动"
    exit 1
fi

echo ""

# 检查配置文件
echo "📄 检查配置文件:"
files=(
    "docker-compose.yml"
    "backend/Dockerfile"
    "frontend/Dockerfile"
    "frontend/nginx.conf"
    "backend/.dockerignore"
    "frontend/.dockerignore"
)

for file in "${files[@]}"; do
    if [ -f "$file" ]; then
        echo "✅ $file"
    else
        echo "❌ $file (缺失)"
    fi
done

echo ""

# 检查Docker Compose配置
echo "🔧 验证Docker Compose配置:"
if docker-compose config &> /dev/null; then
    echo "✅ docker-compose.yml配置正确"
else
    echo "❌ docker-compose.yml配置有错误"
    docker-compose config
    exit 1
fi

echo ""
echo "🎉 Docker配置检查完成！"
echo ""
echo "💡 可以使用以下命令部署:"
echo "  ./scripts/docker_start.sh"
