> 当前使用 Python 自有账号、角色、菜单与权限，不再依赖 calmadmin。首次启动设置至少 12 位的 `ADMIN_PASSWORD`，或读取数据库同目录生成的 `admin-initial-password.txt`；已有账号密码保持不变。请先阅读 [独立登录说明](INDEPENDENT-AUTH.md)。

# Docker 部署

请以 [DEPLOYMENT.md](DEPLOYMENT.md) 为部署入口。当前 Compose 包含 frontend、backend 和独立 worker；默认管理员账号为 `admin`，初始密码按独立登录说明设置，可在 `.env` 覆盖 `ADMIN_PASSWORD`，并需准备持久化数据目录。

- CPU/默认：`docker compose up -d --build`
- GPU：`docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build`
- 配置检查：`docker compose config --quiet`
- 日志：`docker compose logs -f backend worker`
- 停止：`docker compose down`，不删除挂载数据。

不要使用旧版单独的 minimal 配置或仅启动 API 来执行训练；后台任务需要 worker。
