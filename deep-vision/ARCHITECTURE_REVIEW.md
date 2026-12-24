# 架构优化修改审核

本次实现以单机团队平台为边界：Vue + FastAPI + SQLite WAL 事务队列 + 独立计算 worker。数据集、权重、结果仍保存在挂载磁盘；数据库保存用户、会话、审计、任务和版本元数据。

## 审核索引

| 原编号 | 修改结果 | 主要代码 |
|---|---|---|
| 1 | 删除虚假训练进度与资源数据，接入真实状态和资源指标 | `Training.vue`、`useTaskMonitor.js`、`ResourceStatus.vue` |
| 2 | 以数据库代替状态 JSON 和不刷新的内存缓存 | `core/store.py`、`routers/training.py` |
| 3 | API 与计算 worker 独立启动；worker 监控子进程、心跳、超时及退出 | `start_api.py`、`compute_worker.py` |
| 4 | 每个训练任务创建独立数据副本，在副本中修改类别和配置 | `core/jobs.py`、`training_worker.py` |
| 5 | 输出目录由任务 UUID 决定，并从训练器读取实际权重路径 | `training_worker.py` |
| 6 | 文件名、根目录、ZIP 内容、上传体积、视频源白名单校验 | `core/paths.py`、`core/limits.py`、文件及视频工具 |
| 7 | 推理图片通过同源 `/api/static/` 访问，Nginx API 代理优先匹配 | `Inference.vue`、`nginx.conf` |
| 8 | 持久化 models、state 以及原有数据目录 | `docker-compose.yml` |
| 9 | 清理页面定时器、视频采集计时器、服务端视频后台任务 | `Workspace.vue`、视频组件、`core/runtime.py` |
| 10 | SQLite 事务领取队列；独立执行训练、拆帧、导出；支持取消、超时、失联检测 | `core/store.py`、`compute_worker.py` |
| 11 | HTTP 同步计算进入线程池，WebSocket 计算显式调度，限制计算并发与等待 | `routers/inference.py`、`core/inference_pool.py` |
| 12 | 每个视频流持有独立模型跟踪状态，断开时释放 | `utils/inference_utils.py` |
| 13 | 内存帧直接推理；实时采集保留最新一帧；浏览器限制一帧在途 | `core/streams.py`、推理工具、实时组件 |
| 14 | 模型 LRU 缓存上限、视频会话上限，模型使用中拒绝删除/覆盖 | `utils/inference_utils.py`、模型接口 |
| 15 | Cookie 登录、三类角色、管理员创建用户、操作审计、登录失败限流与来源校验 | `core/security.py`、`SessionGate.vue` |
| 16 | 拆分数据集、训练、模型、推理、视频流、运维路由；独立基础设施及输入模型 | `routers/`、`core/`、`yolo_api.py` |
| 17 | 页面懒加载、组件库按需注册、图标按需导入；提取任务监控、标注历史、类别编辑、资源状态 | `main.js`、`composables/`、`components/` |
| 18 | 修复 multipart 推理配置绑定；任务接口与前端等待逻辑统一；从 OpenAPI 生成类型 | `core/schemas.py`、`utils/api.js`、`scripts/generate_api_types.py` |
| 19 | 保存数据副本 SHA-256、训练参数、模型路径、评估指标、导出来源及配置 | `core/jobs.py`、`training_worker.py`、`GET /versions` |
| 20 | 依赖版本及哈希锁定、健康/就绪检查、请求关联 ID、指标、CPU/GPU 配置、测试与 CI | requirements、Compose、`tests/`、`.github/workflows/checks.yml` |

## 有意保留的部署边界

- 当前为**团队共享工作区**：角色控制操作能力，所有已登录用户可以读取团队资源；没有声称实现租户之间的数据隔离。
- 当前为**单机数据库与队列**，数据库放在本地磁盘，不能跨主机通过共享文件系统扩展。多机方案需要替换为 PostgreSQL 与外部任务队列。
- 运行一个 API 实例。视频连接和推理模型由该实例管理，API 重启后用户重新连接视频。训练任务由独立 worker 执行，不随 API 重启终止。
- 默认一个计算 worker，一次执行一个训练/导出/拆帧任务。GPU 模式为显式开启；同一块 GPU 上训练与推理仍需根据实测显存设置缓存与会话额度，没有 GPU 显存自动调度器。
- 失败任务保留原因，不自动重试训练，避免重复训练和产物歧义。可重新提交。
- 模型上传限制为管理员。`.pt` 只应接收管理员信任的模型；子进程和非 root 容器不是恶意模型的安全沙箱。
- CoreML、LiteRT 等格式需要相应平台及导出依赖。基础环境包含训练、推理、TorchScript 与 ONNX 的依赖，实际计算验证覆盖 CPU 训练和 TorchScript 路径；导出不再在请求中临时执行，错误可在任务状态查看。
- 快照清理是显式操作，默认只预览；不会自动删除原始数据、模型和评估结果。

## 审核时建议重点查看

1. 任务状态与取消竞争：`core/store.py`、`compute_worker.py`。
2. 数据副本与路径边界：`core/jobs.py`、`core/paths.py`。
3. 权限变化及团队共享语义：`core/security.py`。
4. 部署新增 worker、管理员密码、挂载目录权限：`DEPLOYMENT.md`。
5. 测试采用临时目录和合成数据；不会用现有数据执行训练。

本次没有发布服务、创建 PR 或修改现有数据集。原有 `frontend/package-lock.json` 和 `frontend/auto-imports.d.ts` 的未提交内容没有回退；构建可能继续更新自动生成的声明。

## 本地验收结果（2026-10-23）

- 后端28项测试通过，启用了真实 CPU 单轮训练和 TorchScript 导出；同时覆盖真实视频拆帧、运行中取消子进程、事务队列并发领取、权限、路径、迁移、数据保护及 WebSocket 清理。
- 前端生产构建通过；页面懒加载、按需注册组件库与图标均进入构建产物。
- CPU 和 GPU 两套 Compose 配置检查通过。
- Python 编译检查、OpenAPI 类型生成和差异格式检查通过。
- Docker 引擎没有运行，因此没有执行容器构建与启动；GPU、ONNX/CoreML/LiteRT 实际导出、真实 RTSP 摄像机和浏览器交互没有现场验收。CI 配置已加入，未在远端运行。
- 真实训练使用临时随机初始化模型和合成图片，验证执行链路与产物完整性，不构成模型精度评估或性能基准。
