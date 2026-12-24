"""Training task execution. Scheduling belongs to compute_worker, never the API."""
import os
import sys
import json
import logging
from logging.handlers import RotatingFileHandler
import traceback
from pathlib import Path
from typing import Dict
import yaml
from core import store
from core.training_pause import PauseAtCheckpoint, save_pause, verify
from utils.dataset_utils import read_classes_file, training_dataset_issue
from yolo_trainer import YOLOTrainer

logger = logging.getLogger(__name__)

def update_task_status_file(task_id, status, progress, message, results=None):
    store.update_task(task_id, status, progress, message, results)

def training_worker_process(task_id: str, config_data: Dict, dataset_path: str, checkpoint=None):
    """独立进程中的训练工作函数"""
    training_logger = logging.getLogger(f"training_{task_id}")
    source_copy = None
    try:
        # 重新配置日志 - 确保训练进程的日志能够正确输出
        log_file = f"temp/training_logs/{task_id}.log"
        os.makedirs("temp/training_logs", exist_ok=True)
        
        # 配置训练进程专用日志
        training_logger = logging.getLogger(f"training_{task_id}")
        training_logger.setLevel(logging.INFO)
        
        # 清除已有的处理器
        training_logger.handlers.clear()
        
        # 添加文件处理器
        file_handler = RotatingFileHandler(log_file, maxBytes=16*1024**2, backupCount=2, encoding="utf-8")
        file_handler.setLevel(logging.INFO)
        file_formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        file_handler.setFormatter(file_formatter)
        training_logger.addHandler(file_handler)
        
        # 添加控制台处理器（输出到标准输出）
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter(f'[TRAINING-{task_id}] %(asctime)s - %(levelname)s - %(message)s')
        console_handler.setFormatter(console_formatter)
        training_logger.addHandler(console_handler)
        
        training_logger.info(f"启动训练进程: {task_id}")
        previous = store.get_task(task_id)['progress'] if checkpoint else 0
        update_task_status_file(task_id, "running", previous, "正在恢复训练断点" if checkpoint else "初始化训练环境...")
        
        from core.jobs import dataset_snapshot
        if checkpoint:
            last = verify(task_id, checkpoint)
            dataset_version = store.get_resource(f'dataset-version:{task_id}')
            dataset_path = str(Path('runs/datasets') / task_id)
        else:
            dataset_path, dataset_version = dataset_snapshot(dataset_path, task_id)
        if issue := training_dataset_issue(Path(dataset_path).resolve()):
            raise ValueError(issue)
        # 解析配置
        model_name = config_data.get('model_name', 'yolov8n.pt')
        source_model = config_data.get('source_model')
        if checkpoint:
            model_name = str(last.resolve())
        elif source_model:
            from core.training_sources import snapshot
            source_copy, source_model = snapshot(source_model, task_id)
            model_name = str(source_copy)
        epochs = config_data.get('epochs', 100)
        img_size = config_data.get('img_size', 640)
        batch_size = config_data.get('batch_size', 16)
        device = config_data.get('device', 'cpu')
        project_name = f'training_{task_id}'
        learning_rate = config_data.get('learning_rate', 0.01)
        class_names = config_data.get('class_names', [])
        
        # 初始化训练器
        training_logger.info(f"初始化YOLO训练器，模型: {model_name}")
        trainer = YOLOTrainer(model_name=model_name)
        trainer.load_model()
        if checkpoint:
            saved = trainer.model.ckpt
            if saved.get('epoch', -1) + 1 != checkpoint['epoch'] or not saved.get('optimizer'):
                raise ValueError('断点缺少训练轮次或优化器状态，已阻止从头训练')
            if Path(saved['train_args']['save_dir']).resolve() != last.resolve().parents[1]:
                raise ValueError('断点训练目录与当前任务不一致')
        elif source_model and source_model['kind'] != 'pretrained':
            names = trainer.model.names
            actual = [names[k] for k in sorted(names)] if isinstance(names, dict) else list(names)
            if actual != source_model['labels']:
                raise ValueError('训练起点类别与冻结记录不一致')
        
        training_logger.info("模型加载完成")
        update_task_status_file(task_id, "running", max(previous, 5.0), "模型加载完成")
        
        # 处理数据集配置
        if dataset_path.endswith('.yaml') or dataset_path.endswith('.yml'):
            # 直接使用提供的YAML配置文件
            dataset_config_path = dataset_path
            trainer.data_config = dataset_path
            training_logger.info(f"使用现有数据集配置文件: {dataset_path}")
        else:
            # 检查数据集目录中是否已有dataset.yaml
            existing_yaml = Path(dataset_path) / "dataset.yaml"
            existing_config = yaml.safe_load(existing_yaml.read_text(encoding='utf-8-sig')) if existing_yaml.is_file() else {}
            
            if checkpoint or (existing_config.get('names') and not class_names):
                # 如果已有配置文件且未提供类别，直接使用现有配置
                dataset_config_path = str(existing_yaml)
                trainer.data_config = str(existing_yaml)
                training_logger.info(f"使用数据集已有配置文件: {existing_yaml}")
            else:
                # 创建新的配置文件
                if not class_names:
                    classes = read_classes_file(Path(dataset_path) / 'classes.txt')
                    class_names = [classes[index] for index in sorted(classes)]
                
                training_logger.info(f"创建数据集配置文件，数据集路径: {dataset_path}")
                
                # 如果用户选择了特定类别，进行类别重映射
                if class_names and len(class_names) > 0:
                    training_logger.info(f"检测到用户选择了 {len(class_names)} 个类别，进行类别重映射...")
                    remap_success = trainer.remap_dataset_classes(dataset_path, class_names)
                    if not remap_success:
                        error_msg = "类别重映射失败"
                        training_logger.error(error_msg)
                        update_task_status_file(task_id, "failed", 0.0, error_msg)
                        return
                
                dataset_config_path = trainer.create_dataset_config(
                    dataset_path=dataset_path,
                    class_names=class_names
                )
                training_logger.info(f"数据集配置文件已创建: {dataset_config_path}")
        
        if source_model:
            data_names = yaml.safe_load(Path(dataset_config_path).read_text(encoding='utf-8-sig'))['names']
            actual_labels = [data_names[k] for k in sorted(data_names)] if isinstance(data_names, dict) else list(data_names)
            if actual_labels != source_model['dataset_labels']:
                raise ValueError('数据集类别在排队后发生变化，请重新核对并发起训练')

        # 验证数据集类别配置
        training_logger.info("验证数据集类别配置...")
        is_valid, issues = trainer.validate_dataset_classes(dataset_path)
        
        if not is_valid:
            error_msg = "数据集类别验证失败:\n" + "\n".join(issues)
            training_logger.error(error_msg)
            training_logger.error("提示: 标注文件中的类别ID必须在 0 到 (nc-1) 范围内")
            training_logger.error("      如果使用AI辅助标注，请确保类别映射正确")
            update_task_status_file(task_id, "failed", 0.0, error_msg)
            return
        
        training_logger.info("数据集类别验证通过")
        
        update_task_status_file(task_id, "running", max(previous, 10.0), "数据集配置完成")
        
        # 设置训练参数
        from core.training_options import build_training_options
        from core.accelerator import cuda_ready
        train_kwargs = build_training_options(config_data, task_id, cuda_available=cuda_ready())

        if checkpoint:
            train_kwargs.update(resume=str(last.resolve()), exist_ok=True)
        training_logger.info(f"训练配置: {train_kwargs}")
        update_task_status_file(task_id, "running", max(previous, 15.0),
            f"从第 {checkpoint['epoch']+1} 轮继续训练" if checkpoint else "开始训练...")
        
        # 开始训练
        training_logger.info("=== 开始YOLO模型训练 ===")
        def epoch_progress(engine):
            progress = 15 + 75 * (engine.epoch + 1) / max(1, engine.epochs)
            update_task_status_file(task_id, "running", progress, f"Epoch {engine.epoch + 1}/{engine.epochs}")
        trainer.model.add_callback("on_train_epoch_end", epoch_progress)
        def pause_after_save(engine):
            if engine.epoch + 1 >= engine.epochs or engine.stop:
                with store.connection() as db:
                    db.execute("""UPDATE tasks SET status='running',progress=90,message='训练已结束，正在收尾'
                        WHERE id=? AND status='pausing'""", (task_id,))
                return
            if store.get_task(task_id)['status'] == 'pausing':
                if save_pause(task_id, engine.epoch + 1, engine.epochs):
                    raise PauseAtCheckpoint()
        trainer.model.add_callback('on_model_save', pause_after_save)
        results = trainer.train(**train_kwargs)
        training_logger.info("=== YOLO模型训练完成 ===")
        
        update_task_status_file(task_id, "running", 90.0, "训练完成，正在生成结果...")
        
        # 生成训练结果图表
        try:
            trainer.plot_results(f'runs/train/{project_name}')
        except Exception as e:
            logger.warning(f"生成结果图表失败: {e}")
        
        # 保存结果信息
        results_info = {
            "config_path": str(dataset_config_path),
            "training_time": "完成",
            "final_metrics": "已保存",
            "project_name": config_data.get('project_name') or '训练模型',
            "run_name": project_name
        }
        
        actual_dir = Path(trainer.model.trainer.save_dir)
        from core.training_artifacts import finalize_best
        best = finalize_best(actual_dir, config_data.get('project_name'))
        results_info['model_path'] = str(best)
        results_info['artifact_name'] = best.name
        results_info['dataset_version'] = dataset_version
        results_info['training_config'] = config_data
        results_info['source_model'] = source_model
        results_info['final_metrics'] = {str(k): float(v) for k, v in getattr(results, 'results_dict', {}).items()}
        # 在模型对象释放前保存逐类别指标，报告不再依赖解析控制台日志。
        try:
            results_info['class_metrics'] = json.loads(json.dumps(results.summary(),
                default=lambda value: value.item(), allow_nan=False))
        except (AttributeError, TypeError, ValueError, IndexError):
            results_info['class_metrics'] = []
        store.save_resource(f"model:{task_id}", "model_version", results_info)
        if config_data.get('auto_export_onnx', True):
            # ONNX 是独立队列任务；导出失败不会把已成功的 PT 训练结果改成训练失败。
            try:
                from core.training_delivery import enqueue_onnx
                results_info['onnx_export_task_id'] = enqueue_onnx(task_id, str(best), config_data.get('img_size', 640))
            except Exception as error:
                results_info['onnx_export_error'] = str(error)
                training_logger.error('ONNX 导出入队失败：%s', error)
            store.save_resource(f"model:{task_id}", "model_version", results_info)
        update_task_status_file(task_id, "completed", 100.0, "训练成功完成！", results_info)
        try:
            from core.training_reports import enqueue_report
            enqueue_report(task_id)
        except Exception as error:
            # 报告入队失败不能撤销已经完成的训练，页面支持单独补生成。
            training_logger.error('分析报告入队失败：%s', error)
        training_logger.info(f"训练任务 {task_id} 成功完成！")
        training_logger.info(f"模型保存路径: {results_info['model_path']}")
        
    except PauseAtCheckpoint:
        training_logger.info("训练已暂停，保留断点和数据集快照")
    except Exception as e:
        error_msg = f"训练失败: {str(e)}"
        training_logger.error(f"训练任务 {task_id} 失败: {e}")
        training_logger.error(traceback.format_exc())
        update_task_status_file(task_id, "failed", 0.0, error_msg)
    finally:
        # 临时起点只服务本次训练，成功产物仍只保留最佳 PT。
        if source_copy and source_copy.is_file():
            source_copy.unlink()
        for handler in tuple(training_logger.handlers):
            handler.close()
            training_logger.removeHandler(handler)

def start_training_process(task_id, config_data, dataset_path):
    store.create_task(task_id, 'training', {'training': config_data, 'dataset_path': dataset_path})
    return True

def get_task_status(task_id):
    return store.get_task(task_id) or {'task_id': task_id, 'status': 'unknown'}

def stop_training_process(task_id):
    return store.cancel(task_id)

def get_active_training_tasks():
    return [t['task_id'] for t in store.list_tasks() if t['status'] in ('pending', 'running', 'cancelling')]
