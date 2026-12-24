> 当前使用 Python 自有账号、角色、菜单与权限，不再依赖 calmadmin。首次启动设置至少 12 位的 `ADMIN_PASSWORD`，或读取数据库同目录生成的 `admin-initial-password.txt`；已有账号密码保持不变。请先阅读 [独立登录说明](../INDEPENDENT-AUTH.md)。

# 视频行为识别系统

> 学习当前后端请先阅读：[Deep Vision 后端学习指南](D:/项目/视觉/deep-vision/BACKEND_LEARNING.md)。下方保留的是早期行为识别说明，当前 API 和计算 worker 的入口以新指南为准。

基于supervision和YOLOv8的本地视频行为识别系统，支持识别跑、跳等人体行为。

## 功能特性

- 🎯 **人体检测**: 使用YOLOv8进行高精度人体检测
- 🏃 **行为识别**: 支持跑步、跳跃、站立等行为识别
- 📊 **实时分析**: 支持实时摄像头和视频文件处理
- 🎨 **可视化**: 使用supervision提供丰富的可视化效果
- 📈 **统计分析**: 提供行为统计和置信度分析
- ⚙️ **可配置**: 支持自定义检测阈值和参数

## 系统架构

```
视频行为识别系统
├── 人体检测 (YOLOv8)
├── 姿态分析 (MediaPipe)
├── 行为分类 (自定义算法)
└── 可视化输出 (Supervision)
```

## 安装依赖

### 1. 克隆项目
```bash
git clone <repository-url>
cd video-behavior-recognition
```

### 2. 安装Python依赖
```bash
pip install -r requirements.txt
```

### 3. 下载YOLOv8模型
系统会自动下载YOLOv8模型，或手动下载：
```bash
wget https://github.com/ultralytics/assets/releases/download/v0.0.0/yolov8n.pt
```

## 使用方法

### 命令行使用

#### 1. 处理视频文件
```bash
# 基本用法
python main.py -i input_video.mp4 -o output_video.mp4

# 不显示预览窗口
python main.py -i input_video.mp4 -o output_video.mp4 --no-preview

# 显示统计信息
python main.py -i input_video.mp4 -o output_video.mp4 --stats
```

#### 2. 实时摄像头识别
```bash
# 使用默认摄像头
python main.py --webcam

# 指定摄像头ID
python main.py --webcam --camera-id 1
```

#### 3. 使用自定义模型
```bash
python main.py -i input_video.mp4 -m yolov8s.pt
```

### 演示程序

运行交互式演示程序：
```bash
python demo.py
```

演示程序提供以下功能：
- 实时摄像头识别
- 单张图像处理
- 批量图像处理
- 自定义阈值分类

## 核心组件

### 1. PoseAnalyzer (pose_analyzer.py)
姿态分析器，负责提取人体姿态特征：
- 关键点坐标提取
- 角度计算
- 距离测量
- 重心计算

### 2. BehaviorClassifier (behavior_classifier.py)
行为分类器，基于姿态特征进行行为识别：
- 跑步检测：基于腿部角度变化和重心变化
- 跳跃检测：基于重心Y轴变化和身体高度变化
- 站立检测：默认状态

### 3. VideoProcessor (video_processor.py)
视频处理器，整合所有组件：
- YOLOv8人体检测
- 姿态特征提取
- 行为分类
- Supervision可视化

## 行为识别算法

### 跑步检测
- **腿部角度变化**: 检测腿部关节角度的大幅变化
- **重心变化**: 检测身体重心在Y轴上的变化
- **腿部角度方差**: 检测腿部角度的变化幅度

### 跳跃检测
- **重心Y轴变化**: 检测身体重心在Y轴上的大幅变化
- **腿部角度变化**: 检测腿部关节的快速变化
- **身体高度变化**: 检测整体身体高度的变化

## 配置参数

### 行为分类阈值
可以在 `behavior_classifier.py` 中调整检测阈值：

```python
self.behavior_thresholds = {
    'running': {
        'min_leg_angle_change': 15.0,      # 最小腿部角度变化
        'min_center_y_variance': 0.01,     # 最小重心Y轴方差
        'min_leg_angle_variance': 10.0     # 最小腿部角度方差
    },
    'jumping': {
        'min_center_y_change': 0.05,       # 最小重心Y轴变化
        'min_leg_angle_change': 20.0,      # 最小腿部角度变化
        'min_body_height_change': 0.03     # 最小身体高度变化
    }
}
```

### 姿态分析参数
可以在 `pose_analyzer.py` 中调整MediaPipe参数：

```python
self.pose = self.mp_pose.Pose(
    static_image_mode=False,
    model_complexity=1,                    # 模型复杂度 (0, 1, 2)
    smooth_landmarks=True,                 # 平滑关键点
    min_detection_confidence=0.5,          # 最小检测置信度
    min_tracking_confidence=0.5            # 最小跟踪置信度
)
```

## 输出格式

### 行为识别结果
```python
{
    'bbox': [x1, y1, x2, y2],           # 检测框坐标
    'behavior': 'running',              # 识别行为
    'confidence': 0.85,                 # 置信度
    'pose_features': {...}              # 姿态特征
}
```

### 统计信息
```python
{
    'running': {
        'count': 150,                   # 检测次数
        'percentage': 45.5              # 占比百分比
    },
    'jumping': {
        'count': 80,
        'percentage': 24.2
    }
}
```

## 性能优化

### 1. 模型选择
- `yolov8n.pt`: 最快，适合实时处理
- `yolov8s.pt`: 平衡速度和精度
- `yolov8m.pt`: 更高精度，较慢

### 2. 处理优化
- 调整图像分辨率
- 使用GPU加速（如果可用）
- 调整检测置信度阈值

### 3. 内存优化
- 限制历史帧数量
- 定期清理缓存
- 使用批处理模式

## 故障排除

### 常见问题

1. **模型下载失败**
   ```bash
   # 手动下载模型
   wget https://github.com/ultralytics/assets/releases/download/v0.0.0/yolov8n.pt
   ```

2. **摄像头无法打开**
   ```bash
   # 尝试不同的摄像头ID
   python main.py --webcam --camera-id 1
   ```

3. **依赖安装失败**
   ```bash
   # 升级pip
   pip install --upgrade pip
   
   # 重新安装依赖
   pip install -r requirements.txt --force-reinstall
   ```

### 调试模式
启用详细日志输出：
```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

## 扩展功能

### 添加新行为
1. 在 `BehaviorClassifier` 中添加新的检测方法
2. 定义相应的阈值参数
3. 更新颜色映射

### 集成其他模型
1. 替换YOLOv8为其他检测模型
2. 替换MediaPipe为其他姿态估计模型
3. 调整特征提取逻辑

## 许可证

本项目采用MIT许可证。

## 贡献

欢迎提交Issue和Pull Request来改进项目。

## 联系方式

如有问题或建议，请通过以下方式联系：
- 提交GitHub Issue
- 发送邮件至项目维护者 