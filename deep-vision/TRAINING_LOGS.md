# 训练日志系统

## 问题解决

之前模型训练过程中不输出日志的问题已经完全解决！现在训练日志可以通过多种方式查看。

## 🔧 解决方案

### 1. 独立进程日志配置

**问题原因**：
- 训练进程在独立进程中运行，日志被隔离
- 缺少日志转发机制
- YOLO库的日志输出配置不当

**解决方法**：
- 为每个训练进程配置专用的日志处理器
- 同时输出到文件和控制台
- 优化YOLO训练参数以确保详细日志输出

### 2. 日志文件存储

**日志文件位置**：
```
temp/training_logs/
├── {task_id_1}.log
├── {task_id_2}.log
└── ...
```

**日志格式**：
```
[TRAINING-abc123] 2025-09-12 10:30:00 - INFO - 启动训练进程: abc123
[TRAINING-abc123] 2025-09-12 10:30:01 - INFO - 初始化YOLO训练器，模型: yolov8n.pt
[TRAINING-abc123] 2025-09-12 10:30:02 - INFO - 模型加载完成
[TRAINING-abc123] 2025-09-12 10:30:03 - INFO - === 开始YOLO模型训练 ===
```

## 📊 日志查看方式

### 1. REST API查看日志
```http
GET /logs/{task_id}?lines=100
```

**响应示例**：
```json
{
  "task_id": "abc123",
  "total_lines": 1500,
  "returned_lines": 100,
  "logs": [
    "[TRAINING-abc123] 2025-09-12 10:30:00 - INFO - 启动训练进程",
    "[TRAINING-abc123] 2025-09-12 10:30:01 - INFO - 模型加载完成",
    "..."
  ]
}
```

### 2. WebSocket实时日志
```javascript
// 连接WebSocket
const ws = new WebSocket('ws://localhost:8000/ws/logs/abc123');

ws.onmessage = function(event) {
    console.log('新日志:', event.data);
};
```

### 3. Docker容器日志
```bash
# 查看容器日志（包含训练日志）
docker-compose logs -f backend

# 查看特定训练任务的日志文件
docker exec -it yolo-backend cat temp/training_logs/abc123.log

# 实时跟踪日志文件
docker exec -it yolo-backend tail -f temp/training_logs/abc123.log
```

### 4. 本地文件查看
```bash
# 查看日志文件
cat data/temp/training_logs/abc123.log

# 实时跟踪
tail -f data/temp/training_logs/abc123.log
```

## 🚀 使用示例

### 1. 启动训练并查看日志

**步骤1：启动训练**
```bash
curl -X POST "http://localhost:8000/train" \
  -H "Content-Type: application/json" \
  -d '{
    "model_name": "yolov8n.pt",
    "epochs": 10,
    "batch_size": 8,
    "project_name": "my_test_training"
  }' \
  -G --data-urlencode "dataset_path=/app/datasets/my_dataset"
```

**响应**：
```json
{
  "task_id": "abc123",
  "status": "pending",
  "message": "训练任务已启动（独立进程）"
}
```

**步骤2：查看日志**
```bash
# 获取最近50行日志
curl "http://localhost:8000/logs/abc123?lines=50"

# 或者实时跟踪
docker exec -it yolo-backend tail -f temp/training_logs/abc123.log
```

### 2. 前端集成示例

**JavaScript代码**：
```javascript
// 获取训练日志
async function getTrainingLogs(taskId, lines = 50) {
    try {
        const response = await fetch(`/api/logs/${taskId}?lines=${lines}`);
        const data = await response.json();
        return data.logs;
    } catch (error) {
        console.error('获取日志失败:', error);
    }
}

// 实时日志监听
function watchTrainingLogs(taskId) {
    const ws = new WebSocket(`ws://localhost:8000/ws/logs/${taskId}`);
    
    ws.onopen = function() {
        console.log('日志WebSocket连接已建立');
    };
    
    ws.onmessage = function(event) {
        const logLine = event.data;
        console.log('新日志:', logLine);
        
        // 添加到日志显示区域
        const logContainer = document.getElementById('log-container');
        const logElement = document.createElement('div');
        logElement.textContent = logLine;
        logContainer.appendChild(logElement);
        
        // 自动滚动到底部
        logContainer.scrollTop = logContainer.scrollHeight;
    };
    
    ws.onclose = function() {
        console.log('日志WebSocket连接已关闭');
    };
    
    ws.onerror = function(error) {
        console.error('日志WebSocket错误:', error);
    };
    
    return ws;
}
```

## 🔍 日志内容说明

### 1. 训练阶段日志

**初始化阶段**：
```
[TRAINING-abc123] 启动训练进程: abc123
[TRAINING-abc123] 初始化YOLO训练器，模型: yolov8n.pt
[TRAINING-abc123] 模型加载完成
[TRAINING-abc123] 创建数据集配置文件，数据集路径: /app/datasets/my_dataset
[TRAINING-abc123] 数据集配置文件已创建: /app/datasets/my_dataset/dataset.yaml
```

**训练过程**：
```
[TRAINING-abc123] === 开始YOLO模型训练 ===
[TRAINING-abc123] 训练配置: {'epochs': 10, 'batch': 8, ...}
[TRAINING-abc123] === 开始训练 10 个epoch ===

# YOLO库的原生训练日志
Epoch    GPU_mem   box_loss   cls_loss   dfl_loss  Instances       Size
  1/10      0.0G      1.234      0.567      0.789         12        640
  2/10      0.0G      1.123      0.456      0.678         12        640
...

[TRAINING-abc123] === YOLO模型训练完成 ===
[TRAINING-abc123] 训练结果已保存到: runs/train/my_test_training
```

**完成阶段**：
```
[TRAINING-abc123] 训练任务 abc123 成功完成！
[TRAINING-abc123] 模型保存路径: runs/train/my_test_training/weights/best.pt
```

### 2. 错误日志

**训练失败时**：
```
[TRAINING-abc123] 训练任务 abc123 失败: CUDA out of memory
[TRAINING-abc123] 错误类型: RuntimeError
[TRAINING-abc123] 错误堆栈: 
Traceback (most recent call last):
  File "training_worker.py", line 131, in training_worker_process
    results = trainer.train(**train_kwargs)
  ...
RuntimeError: CUDA out of memory. ...
```

## 📁 文件结构

```
backend/
├── temp/
│   ├── training_logs/          # 训练日志文件
│   │   ├── abc123.log
│   │   └── def456.log
│   └── training_status/        # 训练状态文件
│       ├── abc123.json
│       └── def456.json
├── training_worker.py          # 训练工作进程（包含日志配置）
├── yolo_trainer.py            # YOLO训练器（优化日志输出）
└── yolo_api.py               # API服务（包含日志查看端点）
```

## 🛠 故障排除

### 1. 日志文件不存在
**问题**：`GET /logs/{task_id}` 返回404
**解决**：
```bash
# 检查日志目录
ls -la temp/training_logs/

# 检查训练任务状态
curl http://localhost:8000/status/{task_id}
```

### 2. 日志内容为空
**问题**：日志文件存在但内容为空
**可能原因**：
- 训练进程启动失败
- 日志配置错误
- 权限问题

**解决**：
```bash
# 检查容器日志
docker-compose logs backend

# 检查进程状态
docker exec -it yolo-backend ps aux | grep training
```

### 3. WebSocket连接失败
**问题**：实时日志WebSocket无法连接
**解决**：
```bash
# 检查WebSocket端点
curl -i -N -H "Connection: Upgrade" \
  -H "Upgrade: websocket" \
  -H "Sec-WebSocket-Version: 13" \
  -H "Sec-WebSocket-Key: test" \
  http://localhost:8000/ws/logs/abc123
```

## 🎯 最佳实践

1. **日志监控**：使用WebSocket实时监控长时间训练
2. **日志清理**：定期清理旧的日志文件
3. **错误处理**：及时查看错误日志定位问题
4. **性能监控**：通过日志监控训练进度和性能指标

现在训练过程的日志输出已经完全正常，你可以通过多种方式实时查看训练进度和详细日志！

