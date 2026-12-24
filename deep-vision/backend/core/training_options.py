"""将已验证的训练配置传入 Ultralytics，保留旧任务的兼容默认值。"""
def build_training_options(config, task_id, *, cuda_available):
    epochs = config.get('epochs', 100)
    device = config.get('device', 'auto')
    return {
        'epochs': epochs, 'imgsz': config.get('img_size', 640),
        'batch': config.get('batch_size', 16),
        'device': ('0' if cuda_available else 'cpu') if device == 'auto' else device,
        'name': f'training_{task_id}', 'lr0': config.get('learning_rate', 0.01),
        # 早停与总轮数独立；0 表示禁用早停，不能用 or 默认值吞掉 0。
        'patience': config.get('patience', 30),
        'fliplr': config.get('horizontal_flip', 0.5), 'flipud': config.get('vertical_flip', 0.0),
        'mosaic': config.get('mosaic', 1.0), 'close_mosaic': config.get('close_mosaic', 10),
        # 关闭epochN.pt；框架内部仍需last.pt做最终处理，成功后统一只保留最佳权重。
        'seed': config.get('seed', 0), 'save_period': -1,
        'cache': False, 'workers': 1, 'verbose': True, 'plots': True,
        'save': True, 'exist_ok': False, 'resume': False,
    }
