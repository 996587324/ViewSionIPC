> 当前使用 Python 自有账号、角色、菜单与权限，不再依赖 calmadmin。首次启动设置至少 12 位的 `ADMIN_PASSWORD`，或读取数据库同目录生成的 `admin-initial-password.txt`；已有账号密码保持不变。请先阅读 [独立登录说明](INDEPENDENT-AUTH.md)。

# Deep Vision 部署与验证

## 架构与运行边界

前端通过同源 `/api/` 访问 API。API 管理权限、资源和任务提交；独立 worker 用事务领取任务并启动计算子进程。SQLite 数据库必须位于本地磁盘。当前支持一个 API 实例、一个默认计算 worker，以及团队共享工作区。

## Docker 启动

1. 默认管理员账号为 `admin`，初始密码按独立登录说明设置。可复制 `.env.example` 为 `.env`，通过 `ADMIN_PASSWORD` 覆盖默认密码。密码只在首次初始化数据库时使用，不会因修改环境变量而自动重设已有账户。
2. 创建 `data/datasets`、`data/models`、`data/exports`、`data/runs`、`data/static`、`data/temp`、`data/state`。
3. Linux 上保证这些目录对容器 UID 10001 可写。新目录可以由主机管理员执行 `chown 10001:10001 data/{datasets,models,exports,runs,static,temp,state}`；已有文件应按主机权限策略处理，先备份再调整。Windows Docker Desktop 由共享目录权限管理。
4. 执行 `docker compose config --quiet` 检查配置，再执行 `docker compose up -d --build`。
5. 访问 `http://localhost:3000` 登录。管理员可以在顶部“用户与审计”创建只读用户和操作员。

后端默认只绑定主机回环地址8000端口；浏览器使用3000端口访问，远程浏览器不需要直接访问8000。对外服务应在入口配置 HTTPS，并设置 `COOKIE_SECURE=true`。部署在 HTTPS 域名时，代理应保留原始 Host。

### GPU

需要主机 GPU 驱动和 NVIDIA Container Toolkit。显式启动：

```sh
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
```

API 与 worker 都能访问 GPU，默认 worker 一次处理一个任务。训练的 `device=auto` 在 GPU 可用时选择 GPU，否则 CPU。`MAX_CACHED_MODELS`、`MAX_VIDEO_SESSIONS` 和 `INFERENCE_THREADS` 必须按实测显存配置；同一张卡不具备显存配额隔离。后端依赖包含 GPU 运行库，首次构建可能较大。

### 视频源

设置 `VIDEO_ALLOWED_HOSTS` 为摄像机主机名/IP的逗号分隔白名单，例如 `127.0.0.1,camera.internal`。空值禁用远程视频源。应结合部署网络出口策略使用；本项不等价于阻止 DNS 重绑定或 HTTP 重定向的网络沙箱。

本地文件视频只能从受控上传目录读取。实时网络视频使用最新帧缓冲，慢消费者会丢弃旧帧；浏览器摄像头限制一帧在途，防止网络堆积。

## 本地开发

使用 Python 3.12+ 和 Node.js 22。后端依赖通过 `requirements.txt` 锁定版本及哈希，建议在虚拟环境中安装：

```sh
cd backend
python -m pip install --require-hashes -r requirements.txt
```

从 backend 工作目录，在两个终端分别运行，API 默认使用管理员初始密码文件，也可在启动前覆盖：

```powershell
$env:ADMIN_PASSWORD = '<至少12位的初始密码>' # 可选：覆盖默认管理员密码
python start_api.py
```

```powershell
python compute_worker.py
```

前端：

```sh
cd frontend
npm ci
npm run dev
```

Linux/macOS 的 `scripts/start_backend.sh` 与 `scripts/start_all.sh` 会一起管理 API 和 worker，默认管理员初始密码按独立登录说明设置，也可提前导出 `ADMIN_PASSWORD` 覆盖。本地开发数据默认位于 backend 下；Docker 使用 data 挂载。不要在二者之间切换后误以为数据已消失，迁移时应明确复制到对应挂载目录。

## 接口行为变化

- 除健康检查和登录外，接口与静态结果需要登录；API 文档也需要已登录会话。
- 角色：reader 可查看，operator 可提交任务及停止任务，admin 可上传模型、删除资源、创建用户及查看审计。资源按团队共享，不隔离租户。
- `/train` 支持 `dataset_id`，保留受目录约束的 `dataset_path` 兼容入口。
- `/export` 和 `/annotation/video/extract-frames` 返回202及 `task_id`。查询 `/status/{task_id}`，完成后从 `results` 读取产物。
- `/stop/{task_id}` 提交取消请求；运行中任务先进入 `cancelling`，worker 终止子进程后为 `cancelled`。
- 推理参数 confidence、iou_threshold、max_detections、save_results 为查询参数，文件仍为 multipart。
- `/versions` 查看训练/数据/导出版本关系；`/metrics` 查看资源、队列、推理窗口延迟和丢帧；`/auth/audit` 查看审计。
- `/health` 检查 API 存活，`/ready` 检查近期 worker 心跳；容器有各自的存活检查。
- 普通文件默认上限 100 MiB；数据集 ZIP 默认 5 GiB（`MAX_DATASET_UPLOAD_BYTES=5368709120`），解压后总量默认 20 GiB（`MAX_EXTRACT_BYTES=21474836480`），最多 200000 个条目（`MAX_EXTRACT_ENTRIES`，包含图片、标签和目录）。前端从服务器读取实际上传限制；数据集上传等待时间为 1 小时。Nginx 数据集入口配置为 5121 MiB（预留 multipart 开销），关闭请求预缓存，并设置 1 小时的上传/响应等待。调整更大上限时同步调整代理配置，预留压缩包、解压内容及临时文件的磁盘空间。

## 备份、恢复与清理

备份前先停止任务提交并让 worker 完成/取消正在运行的任务。停止容器后备份整个 `data`，必须包含 `data/state`、数据集、模型、runs、exports 和 static。SQLite 在线备份须使用其 backup API，不能只复制活动数据库主文件而忽略 WAL。

恢复时使用同一份数据库和文件快照。API 重启不终止独立 worker 的训练；worker 正常退出会将未完成任务标为失败，异常消失的心跳超过120秒后由正在运行的 worker 判为失败。全体 worker 关闭期间，任务不会自行执行。视频会话在 API 重启后重新连接。

训练副本按任务保存，原始数据不随类别筛选改写。清理7天前终态任务的训练副本，先预览：

```sh
cd backend
python -m core.maintenance --days 7
python -m core.maintenance --days 7 --apply
```

清理保留版本哈希、原始数据及模型。显式删除任务记录也保留版本及产物；如要先清理训练副本，应在删除任务记录前执行清理。模型、导出和视频帧暂不自动过期，需按业务保留规则管理容量。

## 验证与依赖更新

```sh
cd backend
pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

`RUN_ML_SMOKE=1` 额外启用真实的一轮 CPU 合成数据训练与 TorchScript 导出测试。测试在临时目录运行，常规测试会执行真实视频拆帧。

```sh
python scripts/generate_api_types.py
cd frontend
npm run build
```

依赖更新时修改 `backend/requirements.in`，用 uv 编译统一平台锁文件：

```sh
uv pip compile backend/requirements.in --python-version 3.12 --universal --generate-hashes --no-emit-index-url --output-file backend/requirements.txt
```

TorchScript 和 ONNX 的基础依赖已锁定到镜像。CoreML、LiteRT 等导出按 Ultralytics 版本及目标平台需要额外依赖；请预装到 worker 镜像并加入锁文件，不应依赖生产运行时自动安装。没有这些依赖时任务会失败并记录原因。

GitHub Actions 执行后端行为测试、前端构建、接口声明一致性及 Compose 配置检查。GPU、真实摄像机和容器启动仍需要部署环境验收。
