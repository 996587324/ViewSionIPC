"""训练成功后生成独立的 ONNX 导出任务，并按明确的工位绑定发布候选模型。"""
import uuid
from pathlib import Path
from core import store


def enqueue_onnx(training_id, model_path, image_size):
    """训练资源保持为 PT；工位只接收静态 FP32、无内置 NMS 的 ONNX。"""
    training = store.get_task(training_id)
    if not training:
        raise ValueError('原训练任务不存在，无法生成 ONNX 导出任务')
    if training['status'] not in ('running', 'completed'):
        raise ValueError('训练任务已取消或尚未运行，不生成自动导出任务')
    export_id = uuid.uuid4().hex
    payload = {'model_path': model_path, 'training_task_id': training_id,
               'config': {'format': 'onnx', 'img_size': image_size, 'optimize': False, 'half_precision': False}}
    if training['config'].get('delivery'):
        payload['delivery'] = {**training['config']['delivery'], 'training_task_id': training_id}
    store.create_task(export_id, 'export', payload, training['owner'])
    return export_id


def publish_training_onnx(payload, export_id, artifact):
    """发布通过合同校验的候选文件，不修改上位机正在执行的配方。"""
    if not payload.get('delivery'):
        return None
    from routers.edge import ReleaseInput, publish_onnx
    delivery = payload['delivery']
    training_id = delivery.get('training_task_id')
    source_task = store.get_task(training_id or export_id)
    if not source_task or (training_id and source_task['status'] != 'completed'):
        raise ValueError('原训练未成功完成，不允许自动下发 ONNX')
    if source_task['status'] in ('cancelled', 'cancelling', 'failed'):
        raise ValueError('任务已取消或失败，不再自动下发 ONNX')
    data = ReleaseInput(export_task_id=export_id, name=delivery['name'],
                        version=('train-' + training_id) if training_id else ('export-' + export_id),
                        product=delivery['product'], station=delivery['station'],
                        evaluation_note='训练完成后自动生成候选 ONNX；尚需在上位机试跑并由现场确认启用。')
    return publish_onnx(data, Path(artifact), source_task['owner'], delivery=delivery)
