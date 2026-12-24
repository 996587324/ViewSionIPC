# Deep Vision 后端学习指南

> 编写日期：2026-10-26。以当前工作区代码为准，包含本次重构后的独立 worker、SQLite 队列和 Cookie 登录。
>
> 适合：会读基础 Python，希望通过实际项目学习后端开发、任务调度和视觉 AI 工程的人。
>
> 这是一份学习路线，不要求你先掌握深度学习算法。先理解一个请求如何进入系统、调用业务、保存状态、返回结果，再深入模型。

## 目录

1. [先确定学习目标](#1-先确定学习目标)
2. [看懂整体结构](#2-看懂整体结构)
3. [准备环境并启动](#3-准备环境并启动)
4. [按顺序阅读源码](#4-按顺序阅读源码)
5. [第一条链路：服务如何启动](#5-第一条链路服务如何启动)
6. [第二条链路：登录与权限](#6-第二条链路登录与权限)
7. [第三条链路：数据集上传与版本](#7-第三条链路数据集上传与版本)
8. [第四条链路：训练任务完整生命周期](#8-第四条链路训练任务完整生命周期)
9. [第五条链路：图片与实时视频推理](#9-第五条链路图片与实时视频推理)
10. [理解数据库与文件存储](#10-理解数据库与文件存储)
11. [亲手调用接口](#11-亲手调用接口)
12. [通过测试理解设计](#12-通过测试理解设计)
13. [调试与常见问题](#13-调试与常见问题)
14. [七天学习安排与练习](#14-七天学习安排与练习)
15. [现有实现的边界](#15-现有实现的边界)
16. [学完后的自查清单](#16-学完后的自查清单)

## 1. 先确定学习目标

第一轮学习完成后，你应当能够独立回答这些问题：

- 浏览器点击“登录”后，请求经过哪些代码？
- `/train` 为什么很快返回，而模型还在训练？
- API 和 worker 不是同一个进程，它们如何共享任务状态？
- 两个 worker 为什么不会正常领取到同一个任务？
- 图片推理、后台训练和视频推理各自在哪执行？
- 为什么每个视频流要有独立的跟踪状态？
- API 重启后，哪些信息还在，哪些连接需要重建？

### 先补这些基础即可

| 基础 | 在本项目中的具体用途 |
|---|---|
| 函数、类、模块导入 | 路由函数、`YOLOTrainer`、模块之间的调用 |
| 字典、列表、JSON | 请求参数、任务配置、模型检测结果 |
| 类型标注 | `TrainingConfig`、`List`、`Optional`、`Literal` |
| 装饰器 | `@router.post`、`@limit_sync`、`@serialized` |
| `with`、`try/finally` | 数据库提交回滚、临时文件与视频资源释放 |
| HTTP | 路径、查询参数、JSON、文件上传、状态码 |
| 基本 SQL | `SELECT`、`INSERT`、`UPDATE`、事务 |
| 线程、进程、协程 | 推理并发、训练隔离、WebSocket 消息处理 |

不用先读完 PyTorch 源码，也不用先学 Kubernetes。遇到一个概念，就回到对应的业务调用链里理解。

## 2. 看懂整体结构

这个后端主要提供五类能力：账号与权限、数据集管理、模型训练、模型管理与导出、图片和视频推理。

```mermaid
flowchart LR
    UI[Vue 前端] --> Proxy[Vite 或 Nginx 代理]
    Proxy --> API[FastAPI 服务]
    API --> DB[(SQLite 数据库)]
    API --> Files[数据集、模型、结果文件]
    API --> Pool[受限线程池与模型缓存]
    Pool --> Predict[图片与实时视频推理]
    Worker[独立 compute_worker] --> DB
    Worker --> Child[任务子进程]
    Child --> Train[训练 / 导出 / 视频拆帧]
    Train --> Files
    Train --> DB
```

先记住三个执行位置：

| 工作 | 当前执行位置 | 客户端如何拿结果 |
|---|---|---|
| 图片推理、AI 辅助标注 | API 进程中的同步路由线程，受并发额度限制 | HTTP 请求等待并返回结果 |
| 训练、模型导出、视频拆帧 | 独立 worker 启动的子进程 | 先返回任务 ID，再查询状态 |
| 实时视频推理 | API 管理连接，阻塞操作交给受限线程池 | WebSocket 连续发送结果 |

**独立进程、线程池、异步连接是不同机制，不能混为一谈。**

### 目录地图

```text
backend/
├── start_api.py                API 启动入口
├── yolo_api.py                 组装业务路由
├── compute_worker.py           队列消费、子进程监督、取消、心跳
├── start_training_worker.py    兼容启动入口，转调 compute_worker.main
├── training_worker.py          单个训练任务的执行逻辑
├── yolo_trainer.py             对 Ultralytics YOLO 的封装
├── core/
│   ├── runtime.py              应用生命周期、共享管理器、视频处理辅助函数
│   ├── schemas.py              参数与响应模型
│   ├── security.py             登录、会话、权限、中间件、审计
│   ├── store.py                数据库、事务队列、资源元数据
│   ├── paths.py                资源路径、文件名和 ZIP 校验
│   ├── limits.py               请求体大小限制
│   ├── inference_pool.py       推理线程池、并发额度和统计
│   ├── streams.py              网络视频最新帧缓冲
│   ├── jobs.py                 数据副本、导出任务、拆帧任务
│   └── maintenance.py          训练副本清理工具
├── routers/
│   ├── datasets.py             数据集接口
│   ├── training.py             训练、任务、日志接口
│   ├── models.py               模型与导出接口
│   ├── inference.py            图片推理、辅助标注、标注视频接口
│   ├── streams.py              视频源、实时流、九宫格接口
│   └── operations.py           健康、就绪、指标、版本接口
├── utils/                      图片、视频、文件、数据集与结果处理
└── tests/                      行为测试与真实计算流程测试
```

注意两个容易混淆的同名文件：

- `core/streams.py` 处理“怎样读取最新视频帧”。
- `routers/streams.py` 处理“客户端怎样连接、配置和停止视频流”。

## 3. 准备环境并启动

如果当前项目已经能运行，直接使用现有环境，不必为学习重复安装依赖或重启正在运行的服务。

### 3.1 新环境安装

以下是 Windows PowerShell 示例，使用 Python 3.12 创建虚拟环境，不要求修改系统脚本执行策略：

```powershell
Set-Location 'D:\项目\视觉\deep-vision'
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r .\backend\requirements.txt
```

项目依赖包含 PyTorch 等大型包，安装时间和磁盘占用可能较大。直接依赖写在 `requirements.in`，解析后的精确版本、间接依赖和哈希写在 `requirements.txt`。

### 3.2 终端一：运行 API

```powershell
Set-Location 'D:\项目\视觉\deep-vision\backend'
..\.venv\Scripts\python.exe start_api.py
```

### 3.3 终端二：运行计算 worker

```powershell
Set-Location 'D:\项目\视觉\deep-vision\backend'
..\.venv\Scripts\python.exe compute_worker.py
```

API 默认使用 8000 端口。前端开发服务通常使用 3000 端口。

**API 和 worker 都从 `backend` 目录启动，并使用同一套数据库与存储配置。** 当前多个模块使用相对路径，从不同目录启动可能连接不同的数据库或读取不同的模型目录。

Docker 模式把主机 `data/` 中的子目录挂载到容器 `/app/` 下；本地模式默认使用 `backend/` 下的目录。两种模式的文件位置不是同一个默认目录。

### 3.4 先观察两个状态

- `/health`：检查 API 是否能响应；不要求登录。
- `/ready`：检查是否有近期 worker 心跳；需要登录。

只启动 API 时，健康检查可以成功，但任务仍会停在 `pending`；这正是需要单独检查 worker 的原因。

## 4. 按顺序阅读源码

第一遍按这张表读，不要从最长的文件开始逐行往下看。

| 顺序 | 文件 | 第一遍只关注什么 |
|---|---|---|
| 1 | [start_api.py](D:/项目/视觉/deep-vision/backend/start_api.py) | Uvicorn 如何找到 `yolo_api:app` |
| 2 | [yolo_api.py](D:/项目/视觉/deep-vision/backend/yolo_api.py) | 业务路由怎样注册 |
| 3 | [runtime.py](D:/项目/视觉/deep-vision/backend/core/runtime.py) | `FastAPI`、`lifespan`、管理器实例 |
| 4 | [operations.py](D:/项目/视觉/deep-vision/backend/routers/operations.py) | 最简单的 GET 接口如何返回数据 |
| 5 | [schemas.py](D:/项目/视觉/deep-vision/backend/core/schemas.py) | 参数的默认值、范围、类型 |
| 6 | [security.py](D:/项目/视觉/deep-vision/backend/core/security.py) | 登录、Cookie、`request.state.user` |
| 7 | [training.py](D:/项目/视觉/deep-vision/backend/routers/training.py) | 任务提交和状态查询 |
| 8 | [store.py](D:/项目/视觉/deep-vision/backend/core/store.py) | `create_task`、`claim`、`update_task`、`cancel` |
| 9 | [compute_worker.py](D:/项目/视觉/deep-vision/backend/compute_worker.py) | 子进程怎样启动和结束 |
| 10 | [training_worker.py](D:/项目/视觉/deep-vision/backend/training_worker.py) | 一个训练任务内部的步骤 |
| 11 | [jobs.py](D:/项目/视觉/deep-vision/backend/core/jobs.py) | 数据副本与导出、拆帧任务 |
| 12 | [inference.py](D:/项目/视觉/deep-vision/backend/routers/inference.py) | HTTP 图片推理的调用链 |
| 13 | [inference_utils.py](D:/项目/视觉/deep-vision/backend/utils/inference_utils.py) | 模型缓存与会话隔离 |
| 14 | [yolo_trainer.py](D:/项目/视觉/deep-vision/backend/yolo_trainer.py) | `load_model`、`predict`、`track`、`train` |
| 15 | [inference_pool.py](D:/项目/视觉/deep-vision/backend/core/inference_pool.py) | 线程、信号量、取消与并发 |
| 16 | [视频路由](D:/项目/视觉/deep-vision/backend/routers/streams.py) | WebSocket 消息和资源清理 |

每读一个函数，做四行笔记：**输入是什么、调用了谁、改变了什么、输出是什么。**

## 5. 第一条链路：服务如何启动

按实际入口追踪：

```text
python start_api.py
  → uvicorn.run("yolo_api:app", ...)
  → 导入 yolo_api.py
  → 从 core.runtime 取出 app
  → 导入并 include_router 各业务模块
  → 应用启动时进入 lifespan()
  → 开始接收 HTTP / WebSocket 请求
```

`yolo_api:app` 中，冒号前面是模块名，后面是模块中暴露的应用对象。

### `lifespan()` 做什么

在 `core/runtime.py` 中，`yield` 前是启动阶段，`yield` 后是退出阶段。

启动阶段包括初始化默认账户、清理并恢复相关内存元信息、导入旧状态文件、加载数据集信息和已保存的视频源；退出阶段取消视频后台任务，并清理模型缓存。

这里还创建了 `InferenceManager`、`FileManager` 等共享实例。业务路由从 `core.runtime` 导入这些实例，因此同一 API 进程里的路由会共享它们。

**模块导入时创建对象，不等于每个请求都创建对象。** 这对理解缓存和多进程部署非常关键。

### 用一个简单接口理解 FastAPI

在 `routers/operations.py` 找到 `/health`：

```python
@router.get("/health")
def health_check():
    # 省略实际统计字段
    return {"status": "healthy"}
```

这里的示例只展示结构，真实函数还返回任务和会话统计。装饰器注册 HTTP 方法与路径；返回的字典会被框架转换为 JSON。

**检查点：**你能否说明 `app` 在哪里创建、路由在哪里挂载、初始化逻辑在哪里执行？

## 6. 第二条链路：登录与权限

主要阅读 `core/security.py`，分清“认证”和“授权”：认证确认你是谁，授权决定你能做什么。

### 6.1 登录流程

```text
POST /auth/login，提交 username / password
  → 检查最近登录失败次数
  → 从 users 表读取用户
  → 使用用户保存的盐重新计算密码哈希
  → 比较哈希
  → 生成随机会话 token
  → 将 token 的 SHA-256 和有效期写入 sessions
  → 用 Set-Cookie 返回原始 token
```

当前不是 JWT 登录。浏览器保存的是 `vision_session` Cookie，服务端通过数据库会话记录确认登录状态。

密码通过带盐的 PBKDF2-HMAC-SHA256 保存；数据库不直接保存明文密码。会话 token 的哈希与密码哈希是两种不同用途，不要混淆。

首次初始化默认账户为 `admin / 123`；可通过 `ADMIN_PASSWORD` 覆盖。已有用户记录时，`bootstrap()` 不会覆盖密码。另外，新建用户接口仍要求密码至少12位，这是与默认管理员初始化不同的校验路径。

### 6.2 每次访问怎样识别身份

`AccessMiddleware` 读取 Cookie、查询未过期会话、获取用户角色，再写入：

```python
scope.setdefault("state", {})["user"] = user
```

路由里就能用：

```python
request.state.user["username"]
```

因此训练接口中的任务 `owner` 来自后端确认过的身份，而不是让前端随意填写一个用户名。

### 6.3 权限与审计

| 角色 | 当前主要能力 |
|---|---|
| `reader` | 查看团队资源；可以退出登录；不能提交计算任务或建立推理 WebSocket |
| `operator` | 查看资源、提交任务、停止任务、进行推理 |
| `admin` | 在操作员基础上，可以上传模型、删除资源、创建用户和查看审计 |

当前是团队共享工作区，**记录 `owner` 不代表实现了“只能查看自己任务”的隔离策略**。

成功进入处理链的请求会生成关联 ID；修改类操作会写入审计，拒绝的访问也有相应记录。`/auth/audit` 查看最近的审计项。

### 6.4 为什么以前出现过“密码正确却无法登录”

后端会比较写请求的 `Origin` 主机与 `Host`。开发代理改写 `Host` 时，浏览器来源可能不再匹配，返回403。

当前 `frontend/vite.config.js` 使用 `changeOrigin: false` 保留浏览器访问的 Host。排查登录问题时，先看状态码和 `detail`，不要先假定密码错了。

**检查点：**你能否解释401、403、密码哈希、会话 token 和 Cookie 各自的含义？

## 7. 第三条链路：数据集上传与版本

### 7.1 上传与整理

沿着下面的函数阅读：

```text
routers/datasets.py::upload_dataset
  → 生成 dataset_id
  → FileManager.save_upload_file
  → core.paths.extract_zip
  → DatasetManager.validate_structure / fix_structure
  → DatasetManager.fix_yaml_config
  → DatasetManager.analyze_dataset
  → store.save_resource
```

上传接口接受 ZIP 文件。文件不是保存进 SQLite 的 BLOB，而是写入 `datasets/<dataset_id>/`，数据库保存它的元信息。

结构修复可能移动这次导入的图片和标注。所谓“训练不改原始数据”，具体指后续训练先创建副本，再在副本里做类别重映射；不代表导入阶段完全不整理文件。

### 7.2 先认识 YOLO 数据

一个便于理解的结构是：

```text
datasets/<dataset_id>/
├── dataset.yaml
├── classes.txt                可选类别文件
├── train/
│   ├── images/example.jpg
│   └── labels/example.txt
└── val/
    ├── images/example.jpg
    └── labels/example.txt
```

检测标注的一行通常是：

```text
class_id center_x center_y width height
0 0.5 0.5 0.4 0.3
```

四个坐标是相对图片尺寸归一化后的值。上例表示类别0的目标位于图片中心，框宽占图片宽度的40%，框高占图片高度的30%。多边形标注是另一种坐标排列，不能把所有文本行都当成检测框五列来解释。

配置示例：

```yaml
path: .
train: train/images
val: val/images
nc: 2
names:
  0: person
  1: car
```

### 7.3 为什么使用训练副本

`core/jobs.py::dataset_snapshot()` 把数据集复制到 `runs/datasets/<task_id>/`，计算文件相对路径及内容的 SHA-256，调整副本的 YAML 路径，再保存版本元数据。

后续 `remap_dataset_classes()` 修改的是副本中的标注。这样选择部分类别训练，不会直接过滤掉源数据的其他类别。

注意哈希的时机：当前哈希在改写副本 YAML、训练类别重映射之前计算，更适合表示复制时的输入内容。它不是所有处理结束后的最终目录哈希，也不等于完整的实验可复现保证。

### 7.4 路径校验要读哪些函数

- `filename()`：拒绝含路径分隔符等非法文件名。
- `within()`：解析路径后，确认位于指定根目录内部。
- `extract_zip()`：检查条目路径、符号链接、总声明解压量和文件数量。
- `FileManager.copy_upload()`：分块写入并限制文件大小。

`Path.resolve()` 与根目录判断的作用，是避免客户端把一个普通资源参数变成访问其他文件的路径。

**检查点：**找出“源数据集目录”和“训练副本目录”，说明类别筛选发生在哪一个目录。

## 8. 第四条链路：训练任务完整生命周期

这是整个后端最值得先学透的一条链路。

### 8.1 API 只提交任务

`routers/training.py::start_training()` 接收 `TrainingConfig`，解析数据集与模型路径，生成任务 ID，然后调用：

```python
store.create_task(
    task_id,
    "training",
    {"training": config.model_dump(), "dataset_path": dataset_path},
    request.state.user["username"],
)
```

返回的 `pending` 表示任务已经入库排队，不表示已经开始模型计算，也不表示训练成功。

这里的 `/train` 当前返回 HTTP 200；导出和拆帧提交接口返回202。它们都属于“先返回任务 ID”的使用方式，不要仅凭状态码判断任务是否完成。

### 8.2 worker 领取任务

`compute_worker.main()` 大约每秒执行一次主循环：写心跳、处理失联任务、监督当前子进程、空闲时领取新任务。

`store.claim()` 的关键结构是：

```sql
BEGIN IMMEDIATE;
SELECT id FROM tasks WHERE status='pending' ORDER BY created_at LIMIT 1;
UPDATE tasks SET status='running', worker=?, updated_at=? WHERE id=?;
```

查询和更新处于同一个写事务里，正常情况下其他领取者不能同时把同一个待处理任务领走。

SQLite WAL 不等于无限制并行写入。这里依赖的是事务保证领取操作的一致性。

### 8.3 子进程真正训练

```mermaid
sequenceDiagram
    participant C as 客户端
    participant A as API
    participant D as SQLite
    participant W as worker
    participant P as 任务子进程
    C->>A: POST /train
    A->>D: 创建 pending 任务
    A-->>C: task_id
    W->>D: 事务领取，标记 running
    W->>P: spawn 启动任务
    P->>P: 复制数据、加载模型、训练
    P->>D: 更新进度、保存版本与结果
    loop 查询进度
        C->>A: GET /status/{task_id}
        A->>D: 读取任务
        A-->>C: status / progress / results
    end
```

`training_worker_process()` 的阅读顺序：

1. 配置任务日志。
2. 创建训练数据副本。
3. 加载模型。
4. 选择或创建数据集配置，必要时重映射类别。
5. 校验数据集类别。
6. 整理训练参数并注册 epoch 回调。
7. 调用 `trainer.train()`。
8. 保存图表，读取实际输出目录并确认 `best.pt` 存在。
9. 保存参数、数据版本、最终指标和模型路径，更新为 `completed`。

用户填写的 `project_name` 保留在训练配置中，实际训练目录名由 `training_<task_id>` 决定。定位产物时优先看任务 `results.model_path`，不要猜目录名。

### 8.4 进度怎样产生

初始化、模型加载、数据配置等阶段会更新状态。训练中的 `on_train_epoch_end` 回调根据真实 epoch 更新进度，训练阶段映射到约15%～90%，剩余部分用于生成与确认结果。

因此它是**基于真实训练事件的阶段进度**，不是准确的剩余时间估算。

### 8.5 状态流转与取消

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> running: worker 领取
    pending --> cancelled: 排队时取消
    running --> completed: 结果确认成功
    running --> failed: 异常或超时
    running --> cancelling: 提交取消请求
    cancelling --> cancelled: 子进程终止后确认
```

先读 `cancel()`，再读 `update_task()` 的 SQL 条件：

- 排队中取消，可以直接成为 `cancelled`。
- 执行中取消，先写入 `cancelling`，由 worker 终止子进程。
- 任务进入 `cancelling` 后，普通成功更新不能把它覆盖成 `completed`。
- `completed`、`failed`、`cancelled` 是普通更新路径中的终态。

这是在处理“用户取消”和“模型刚好训练结束”之间的竞争。心跳失联恢复另有直接更新逻辑，失联任务也可能被标为 `failed`，需要结合 `recover_stale()` 阅读。

`mp.get_context("spawn")` 启动全新的 Python 子进程，因此子进程更新自己的普通字典，不会自动改变 API 的字典。状态需要落到双方都能访问的数据库。

**检查点：**关闭 API、关闭 worker、取消一个任务，这三种操作的后果分别是什么？

## 9. 第五条链路：图片与实时视频推理

### 9.1 图片推理

```text
POST /predict
  → 权限与参数校验
  → @limit_sync 获取计算额度
  → 上传图片保存到临时文件
  → InferenceManager.get_or_load_model
  → YOLOTrainer.predict
  → 提取 boxes、类别、置信度
  → ResultManager 整理图片结果
  → 返回 JSON
  → finally 清理临时文件
```

当前单图上传路径仍会使用临时文件；“移除逐帧落盘”指的是实时视频帧的推理路径，不是说整个系统完全不用临时文件。

`model_path` 和置信度等通过查询参数传递，图片通过 multipart 传递。`InferenceConfig = Depends()` 负责从查询参数构造配置，不能把这个接口误认为“上传文件同时附带任意 JSON 请求体”。

### 9.2 模型缓存与模型锁

`InferenceManager` 管理两类实例：

| 缓存 | 键 | 作用 |
|---|---|---|
| `models_cache` | 模型路径 | 普通图片推理复用模型，使用 LRU 淘汰 |
| `sessions` | 视频会话 ID | 不同视频会话拥有独立的模型及 tracker 状态 |

这里不是只分离 tracker、共享同一个底层模型；当前实现为视频会话分别加载 `YOLOTrainer`，隔离更直接，但也会增加内存或显存占用。

`YOLOTrainer` 上的 `@serialized` 使用实例锁保护模型调用；管理器自己的锁则保护缓存管理。**缓存字典的锁和模型推理的锁，保护的是不同对象。**

### 9.3 `def`、`async def`、线程、进程

| 写法或机制 | 在本项目中怎样理解 |
|---|---|
| 同步路由 `def` | FastAPI 把同步路径操作放进线程池执行 |
| `async def` | 用于等待消息、发送结果、调度异步操作 |
| `asyncio.create_task()` | 创建协程任务，不会自动创建线程或计算进程 |
| `run_in_executor()` | 把阻塞函数交给线程执行 |
| `multiprocessing.Process` | 启动独立子进程，主要用于后台计算任务 |

不要在 WebSocket 的协程里直接堆积同步模型调用，期待 `async` 自动让计算并行。

### 9.4 推理并发限制

阅读 `core/inference_pool.py`：

- `slots` 是线程级计算额度，HTTP 计算和显式调度的操作都会使用它。
- `executor` 是实时处理使用的专用线程池。
- `capacity` 限制通过异步 `run()` 进入调度的在途操作数量，不是所有 HTTP 请求的全局连接上限。
- 等待超过一定时间会返回503，提示资源繁忙。
- 协程取消后会等待已开始的底层线程调用结束，再进入后续清理，避免模型或视频捕获对象仍在使用时被释放。

这些限制控制当前 API 进程的资源使用，不是跨机器的 GPU 调度。

### 9.5 实时视频：协议、帧、跟踪

从 `routers/streams.py::websocket_realtime_inference()` 开始，找到这些消息类型：

| 消息 | 用途 |
|---|---|
| `frame` | 浏览器发送图像及配置，服务端处理一帧 |
| `start_server_stream` | 服务端开始读取网络或已上传的视频 |
| `config_update` | 更新当前推理配置 |
| `get_stats` | 查询会话统计 |

返回结果主要包括检测列表、推理耗时、标注图片和统计信息。日志 WebSocket 是文本行协议，推理 WebSocket 是 JSON 消息协议，二者不能使用同一套解析方式。

实时帧在内存中传递，经过 RGB/BGR 转换后进入 `track()`。`persist=True` 让同一视频流的连续帧保留跟踪状态，因此不同流不能直接共用同一份状态。

网络视频使用 `LatestCapture`：后台线程持续读取，只保留一张最新帧。推理落后时，新帧覆盖旧帧并增加丢帧计数，优先避免监控画面越来越滞后。

浏览器摄像头则由前端控制一帧在途。两种机制在不同位置解决积压问题，不要把最新帧缓冲误认为可靠消息队列。

### 9.6 断开连接为什么要清理

跟踪 `finally`、`cancel_stream()`、`cleanup_video_capture()`、`release_session()`：它们负责停止后台任务、释放视频捕获对象、清理会话模型。

只删掉一个 WebSocket 引用，并不代表摄像机读取线程和模型内存已经释放。

**检查点：**为什么同一模型的图片请求可以尝试复用实例，而多个跟踪视频流需要分别维护状态？

## 10. 理解数据库与文件存储

### 10.1 六张表

| 表 | 保存内容 | 建议先看哪些字段 |
|---|---|---|
| `tasks` | 任务类型、状态、进度、配置、结果 | `id`、`kind`、`status`、`payload`、`worker` |
| `workers` | 工作进程心跳 | `id`、`heartbeat` |
| `users` | 用户、密码哈希、角色 | `username`、`role` |
| `sessions` | 会话 token 哈希和有效期 | `username`、`expires` |
| `audit` | 操作审计 | `actor`、`action`、`resource`、`status` |
| `resources` | 数据集、视频、训练版本、导出元信息 | `id`、`kind`、`metadata` |

`resources` 是一张通用元数据表，并没有为每一类资源分别建立完整的关系表和外键模型。

`store.decode()` 会把数据库 `id` 改为接口中的 `task_id`，把 `payload` JSON 解码为 `config`。所以 SQL 里查到的列名与 API 返回的字段名不完全相同。

### 10.2 文件位置

| 相对后端工作目录的位置 | 主要用途 |
|---|---|
| `state/platform.db` | 默认数据库 |
| `datasets/<dataset_id>/` | 已导入的数据集 |
| `models/` | 上传的自定义模型 |
| `runs/datasets/<task_id>/` | 训练数据副本 |
| `runs/train/training_<task_id>/` | 训练产物，实际路径以任务结果为准 |
| `runs/predict/` | 图片预测产物 |
| `static/results/` | 提供访问的结果图片 |
| `static/videos/` | 上传的视频 |
| `static/frames/<task_id>/` | 拆帧结果 |
| `exports/<task_id>/` | 模型导出产物 |
| `temp/training_logs/<task_id>.log` | 训练日志 |

数据库中的一条记录不会自动携带磁盘上的图片和模型。备份、迁移时，需要一起考虑数据库与文件。

### 10.3 只读观察数据库

在后端目录、使用项目 Python 环境运行下面的 Python 代码。`mode=ro` 可以避免路径填错时意外创建一个空库。

```python
import sqlite3

with sqlite3.connect("file:state/platform.db?mode=ro", uri=True) as db:
    print("任务：")
    for row in db.execute(
        "SELECT id, kind, status, progress, worker FROM tasks "
        "ORDER BY created_at DESC LIMIT 10"
    ):
        print(row)
    print("心跳：", db.execute("SELECT id, heartbeat FROM workers").fetchall())
```

如果配置了 `DATABASE_PATH`，把示例 URI 替换为对应数据库位置。学习阶段先读状态，不要靠手工修改 SQL 来“修好”任务。

### 10.4 先掌握这些配置

| 配置 | 当前作用 |
|---|---|
| `ADMIN_PASSWORD` | 首次初始化管理员密码，未设置时默认123 |
| `DATABASE_PATH` | 数据库文件位置 |
| `COOKIE_SECURE` | 是否仅通过 HTTPS 发送会话 Cookie |
| `MAX_UPLOAD_BYTES` | 上传限制；默认100 MiB，请求体限制另预留 multipart 开销 |
| `MAX_QUEUED_TASKS` | 待执行及活跃任务总量上限，默认100 |
| `TASK_TIMEOUT_SECONDS` | 单任务超时，默认86400秒 |
| `INFERENCE_THREADS` | 推理线程与计算额度，默认2 |
| `MAX_PENDING_INFERENCE` | 异步推理调度的在途额度，默认8 |
| `MAX_CACHED_MODELS` | 普通模型缓存上限；代码默认4，Compose 默认覆盖为2 |
| `MAX_VIDEO_SESSIONS` | 视频模型会话上限，默认9 |
| `VIDEO_ALLOWED_HOSTS` | 允许连接的视频主机白名单 |

`utils/constants.py` 中的 `MAX_UPLOAD_SIZE_MB=500` 不是当前上传限制的最终依据，应继续追到真正使用的校验代码。也不要仅设置 `STORAGE_ROOT` 就认为所有相对目录会跟着迁移；其他模块仍然使用工作目录下的路径。

## 11. 亲手调用接口

以下示例是供你手动执行的学习步骤，编写文档时没有运行训练、导出、删除或清理操作。

使用 PowerShell 7。以下请求直连 API 8000端口，**不加 `/api` 前缀**；通过前端3000端口访问时，路径才有代理前缀 `/api`。

### 11.1 登录并保持会话

```powershell
$base = 'http://localhost:8000'
$body = @{ username = 'admin'; password = '123' } | ConvertTo-Json
Invoke-RestMethod -Uri "$base/auth/login" -Method Post `
  -ContentType 'application/json' -Body $body -SessionVariable visionSession

Invoke-RestMethod -Uri "$base/auth/me" -WebSession $visionSession
Invoke-RestMethod -Uri "$base/health"
Invoke-RestMethod -Uri "$base/ready" -WebSession $visionSession
```

如果之前初始化过其他密码，使用现有密码。PowerShell 的会话 Cookie 不会自动同步到浏览器。

想查看 Swagger 接口文档，可以先在浏览器 `http://localhost:3000` 登录，再以相同主机名打开 `http://localhost:8000/docs`。不要混用 `localhost` 和 `127.0.0.1`，它们的 Cookie 主机不同。

### 11.2 先查询，再计算

```powershell
$datasets = Invoke-RestMethod -Uri "$base/datasets" -WebSession $visionSession
$datasets.datasets | Format-Table id, name, image_count, label_count

Invoke-RestMethod -Uri "$base/models" -WebSession $visionSession
Invoke-RestMethod -Uri "$base/tasks" -WebSession $visionSession
Invoke-RestMethod -Uri "$base/metrics" -WebSession $visionSession
```

观察响应的顶层结构，例如数据集列表在 `datasets` 字段、任务列表在 `tasks` 字段，而不是所有接口都直接返回数组。

### 11.3 可选：提交一个小训练任务

这一步会真实占用计算资源并生成文件。先准备好正确的数据集和可用模型，确认 worker 正在运行。

```powershell
if (-not $datasets.datasets.Count) { throw '请先通过页面上传学习用数据集' }
$datasetId = $datasets.datasets[0].id
$config = @{
  model_name = 'yolov8n.pt'
  epochs = 2
  batch_size = 2
  img_size = 320
  device = 'cpu'
  learning_rate = 0.01
  class_names = @()
  project_name = 'learning_demo'
} | ConvertTo-Json

$task = Invoke-RestMethod -Uri "$base/train?dataset_id=$datasetId" `
  -Method Post -ContentType 'application/json' -Body $config -WebSession $visionSession
$task.task_id

Invoke-RestMethod -Uri "$base/status/$($task.task_id)" -WebSession $visionSession
Invoke-RestMethod -Uri "$base/logs/$($task.task_id)?lines=20" -WebSession $visionSession
```

`class_names` 为空时，训练会优先使用数据集已有配置。模型未在本地准备好时，受支持的预训练标识可能触发首次下载；这类下载不是“模型缓存命中”。排队期间日志文件尚不存在，查日志可能返回404。

需要停止这个学习任务时，执行：

```powershell
Invoke-RestMethod -Uri "$base/stop/$($task.task_id)" -Method Post -WebSession $visionSession
```

再查一次状态，观察是直接 `cancelled`，还是先 `cancelling`。

### 11.4 可选：单张图片推理

同样会执行真实模型计算。PowerShell 7 的 `-Form` 用来构造 multipart：

```powershell
$imagePath = Read-Host '请输入测试图片的绝对路径'
if (-not (Test-Path -LiteralPath $imagePath -PathType Leaf)) { throw '图片不存在' }
$result = Invoke-RestMethod `
  -Uri "$base/predict?model_path=yolov8n.pt&confidence=0.5&iou_threshold=0.7&max_detections=100&save_results=true" `
  -Method Post -Form @{ file = Get-Item -LiteralPath $imagePath } -WebSession $visionSession
$result.results.detections
```

对照 `InferenceConfig` 与 `trainer.predict()`，确认查询参数确实进入模型调用。先理解置信度是筛选阈值，不要把提高阈值简单理解为模型本身变得更准确。

### 11.5 接口速查

| 方法 | 路径 | 请求重点 | 返回方式 |
|---|---|---|---|
| POST | `/auth/login` | JSON 账号密码 | 用户信息及 Cookie |
| GET | `/auth/me` | Cookie | 当前用户 |
| POST | `/upload/dataset` | multipart `file` | 数据集 ID 和信息 |
| GET | `/datasets` | 可选 `refresh=true` | 数据集列表 |
| POST | `/train` | 查询参数 `dataset_id`；JSON 训练配置 | 任务 ID，当前为200 |
| GET | `/status/{task_id}` | 路径中的任务 ID | 任务状态和结果 |
| POST | `/stop/{task_id}` | 任务 ID | 取消后的状态 |
| GET | `/logs/{task_id}` | 可选查询参数 `lines` | 日志片段 |
| GET | `/tasks` | 可选查询参数 `limit` | 最近任务列表 |
| POST | `/predict` | multipart 文件；查询参数配置 | 同步推理结果 |
| POST | `/predict/batch` | multipart `files`；查询参数配置 | 同步批量结果 |
| GET | `/models` | Cookie | 模型列表 |
| POST | `/models/upload` | multipart 模型文件，管理员 | 模型信息 |
| POST | `/export` | 查询参数 `model_path`；JSON 导出配置 | 任务 ID，202 |
| POST | `/annotation/video/extract-frames` | 查询参数视频与拆帧设置 | 任务 ID，202 |
| GET | `/versions` | Cookie | 版本元信息 |
| WS | `/ws/realtime/{session_id}` | Cookie；JSON 消息 | 连续推理结果 |
| WS | `/ws/grid/{grid_id}` | Cookie；JSON 消息 | 多路视频结果 |
| WS | `/ws/logs/{task_id}` | Cookie | 文本日志行 |

导出和拆帧都复用 `tasks` 表，通过 `kind` 区分为 `export`、`frames`，不是另外一套任务系统。模型导出的业务实现是 `core/jobs.py::export_job()`，不能只看 `YOLOTrainer.export_model()` 这个兼容方法来理解现有接口。

## 12. 通过测试理解设计

测试比大段业务代码更适合帮助你确认“这个设计要保证什么”。

优先阅读下面这些测试：

| 测试 | 应当学到的行为 |
|---|---|
| `test_concurrent_claims_never_duplicate` | 多领取者不会正常拿到重复任务 |
| `test_cancellation_wins_over_concurrent_success` | 取消请求不被成功更新覆盖 |
| `test_status_is_fresh_and_survives_new_connection` | 状态来自持久化存储 |
| `test_training_snapshot_preserves_source` | 修改训练副本不影响源数据 |
| `test_sessions_have_independent_trackers` | 不同视频流隔离跟踪实例 |
| `test_prediction_parameters_reach_model` | 前端配置能够传到模型调用 |
| `test_websocket_auth_and_disconnect_cleanup` | 连接需要身份，断开后清理 |
| `test_running_task_cancellation_stops_the_child` | 运行中的子进程确实会终止 |

`tests/test_platform.py` 中的 `IsolatedTest` 使用临时工作目录、临时数据库和配置替换，帮助测试与当前业务数据分离。

运行已有测试，先安装测试依赖：

```powershell
Set-Location 'D:\项目\视觉\deep-vision\backend'
..\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

普通测试含真实视频拆帧与进程行为验证，但真实 CPU 训练与导出测试默认跳过。需要验证完整计算链时再设置：

```powershell
$env:RUN_ML_SMOKE = '1'
try {
  ..\.venv\Scripts\python.exe -m unittest discover -s tests -p test_worker.py -v
} finally {
  Remove-Item Env:RUN_ML_SMOKE -ErrorAction SilentlyContinue
}
```

这类测试使用合成图片和临时模型，验证的是链路与产物，不是模型精度。这里只提供命令，本学习文档没有重新执行这些测试。

## 13. 调试与常见问题

### 推荐设置断点的位置

| 场景 | 建议断点 |
|---|---|
| 登录请求被拒绝 | `AccessMiddleware.__call__`、`login` |
| 训练提交失败 | `start_training`、`within`、`create_task` |
| 任务一直排队 | `compute_worker.main`、`store.claim` |
| 训练参数不生效 | `training_worker_process` 中组装 `train_kwargs` 的位置 |
| 检测结果异常 | `predict_image`、`YOLOTrainer.predict`、`_extract_detections` |
| 视频串流或断开不释放 | `get_or_load_model`、`cancel_stream`、`cleanup_video_capture` |

调试 API 不能自动让你进入独立任务子进程。深度调试训练时，需要使用编辑器的子进程调试支持，或在独立学习环境中针对执行函数调试。

### 按现象查原因

| 现象 | 先检查什么 |
|---|---|
| 登录返回401 | 账号、现有数据库密码、Cookie |
| 登录或写请求返回403 | `Origin` 与 `Host`、角色权限 |
| 登录返回429 | 是否触发5分钟内失败次数限制 |
| 配置提交返回422 | 参数类型、范围、JSON 与查询参数位置 |
| 上传返回413 | Nginx、请求体和文件写入限制 |
| 任务始终 `pending` | worker 是否运行；API/worker 是否连到同一数据库 |
| `/ready` 返回503 | 是否有120秒内的 worker 心跳；本请求是否已登录 |
| 推理返回503 | 计算额度或视频会话上限 |
| 重建容器后模型找不到 | `models` 挂载位置、当前运行模式与工作目录 |
| 页面图片404 | 返回的 `/static/` 路径与代理 `/api/` 前缀 |
| 实时画面越来越慢 | 采集与推理速率、帧积压、编码传输耗时 |
| 任务结束但找不到结果 | 任务 `results`、实际模型输出目录、文件挂载 |

日志中的 `request_id` 用来定位一次请求；`task_id` 用来追踪一个后台任务；`session_id` 用来追踪一条视频会话。三者不是同一个编号。

## 14. 七天学习安排与练习

每一天按自己的基础安排1～2小时；某一条链路没理解，可以多花一天，不必强行按时完成。

| 天数 | 阅读与动手 | 当天应交出的学习笔记 |
|---|---|---|
| 第1天 | 启动入口、runtime、operations；调用健康检查 | 手画启动流程，指出 API 与 worker 的入口 |
| 第2天 | schemas、security；观察登录和 Cookie | 写出一次登录与一次受保护请求的区别 |
| 第3天 | datasets、文件和路径工具 | 画出上传后文件、数据集 ID、元信息的关系 |
| 第4天 | training 路由、store、compute_worker | 手写任务状态机，解释事务领取与取消竞争 |
| 第5天 | training_worker、jobs、YOLOTrainer | 列出训练配置如何变成模型参数，定位数据副本 |
| 第6天 | inference、模型缓存、线程池、视频流 | 比较同步图片、后台任务、WebSocket 三种执行方式 |
| 第7天 | 读关键测试；完成下方一个小练习 | 用代码和测试说明你理解的一项行为 |

### 练习一：增加一个只读学习接口

在独立学习分支中，给 `routers/operations.py` 加一个 `/learning/ping`，返回服务名称与时间。不要加入匿名白名单，直接复用当前登录校验。

验收：未登录返回401，登录后返回200；能说明它为什么自动受到中间件保护。

### 练习二：给训练参数增加更精细的校验

当前 `img_size` 有范围校验。尝试增加“必须是32的倍数”的校验，先写清楚允许和拒绝的输入，再补测试。

验收：合法参数能提交，不合法参数返回明确的422；不能先创建任务再告诉客户端校验失败。

### 练习三：给任务列表加状态筛选

为 `/tasks` 增加可选的 `status` 参数，沿着路由、存储查询、响应和测试四个位置修改。先用只读查询完成，不涉及删除任务。

验收：不传参数兼容原行为；传 `running` 只返回对应状态；SQL 使用参数绑定。

### 练习四：解释一次“取消与完成同时发生”

不需要真的跑一个长训练。仿照队列测试，创建临时任务、标记运行、发起取消、尝试写成功，再确认最终状态。

验收：能指出 `update_task()` 中哪一个条件保护了取消请求。

以上是后续学习练习，不是已经加入当前项目的接口或功能。

## 15. 现有实现的边界

学习现有代码时，要区分“项目已经实现的行为”和“以后可以演进的架构”。

- **当前是单机 SQLite 事务队列**，没有 Redis、Celery、PostgreSQL 或跨机器调度。
- **默认运行一个 API 实例**。视频连接、模型和部分统计保存在该进程内存中，不能直接增加 API 进程数就假定一切共享。
- **默认一个 worker 同时执行一个后台任务**。`spawn` 是任务执行子进程，不是每个 HTTP 请求都起一个进程。
- **没有自动重试训练或自动断点续训**。失联任务会被判断失败，需检查原因后重新提交。
- **`owner` 是记录，不是租户隔离**。当前登录用户共享团队资源，角色决定操作能力。
- **线程池额度不是 GPU 显存调度器**。不同视频流分别加载模型，需要按硬件控制会话数。
- **快照与参数记录不等于完全可复现**。库版本、模型输入、随机性和训练硬件也影响结果；当前不能把快照哈希解释为完整实验环境版本。
- **`/metrics` 的 `gpu` 当前为 `None`**，不表示 GPU 使用率为零；`/health` 中部分任务统计基于最近列表，也不是无限历史的精确全量计数。
- **异常有时会被转成带 `error` 字段的结果**。例如实时推理工具内部会捕获异常，不能仅靠 HTTP 状态码或“检测数为0”判断模型是否正常。
- **清理是显式操作**。`core.maintenance` 默认只预览候选副本，带 `--apply` 才删除；学习时先阅读，不必执行删除。

### 哪些代码先不要当主线

`backend/README.md` 保留了早期行为识别说明，其中一些 `main.py`、`demo.py` 示例不对应当前后端入口。学习当前项目以本指南和真实路由为准。

`utils/task_manager.py` 仍有内存任务管理方法，但当前后台任务的状态真相在 `core/store.py`；runtime 使用它的 ID 生成能力，不等于现在仍用它的字典调度训练。

`training_worker.py` 底部的兼容函数以及 `start_training_worker.py` 也不能代替完整主链路：当前训练 API 是直接入数据库队列，实际消费者为 `compute_worker.py`。

`core/runtime.py` 仍承担较多共享状态和视频辅助逻辑，并不是所有路由都已成为完全独立的服务层。先理解实际依赖，再考虑怎样继续降低耦合。

## 16. 学完后的自查清单

- [ ] 我能从 `start_api.py` 追到任意一个已注册接口。
- [ ] 我能区分 URL 路径、查询参数、JSON 请求体和 multipart 文件。
- [ ] 我知道当前登录用 Cookie 会话，而不是 JWT。
- [ ] 我能解释 `request.state.user` 从哪里来。
- [ ] 我知道为什么 `/train` 返回成功不等于训练完成。
- [ ] 我能画出 pending、running、cancelling 和终态之间的关系。
- [ ] 我能解释 `BEGIN IMMEDIATE` 在领取任务中的作用。
- [ ] 我知道 API 和 worker 怎样共享数据库与文件。
- [ ] 我能定位一个任务的源数据、训练副本、日志与权重。
- [ ] 我知道普通模型缓存和视频会话模型的区别。
- [ ] 我能解释为什么 `create_task()` 不会自动让阻塞计算变成并行。
- [ ] 我能通过一个行为测试说明设计需要保证什么。

建议第一步只做一件事：**阅读 `start_api.py → yolo_api.py → core/runtime.py → routers/operations.py`，然后亲手调用 `/health`。** 第一条链路读通后，再开始登录与训练。

---

配套资料：[部署说明](D:/项目/视觉/deep-vision/DEPLOYMENT.md) · [架构修改审核](D:/项目/视觉/deep-vision/ARCHITECTURE_REVIEW.md) · [后端行为测试](D:/项目/视觉/deep-vision/backend/tests/test_platform.py) · [真实任务测试](D:/项目/视觉/deep-vision/backend/tests/test_worker.py)
