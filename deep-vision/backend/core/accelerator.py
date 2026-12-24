"""Device selection for the single-GPU workstation."""
import logging
import os
from functools import lru_cache

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def cuda_ready():
    if os.getenv('VISION_DEVICE', 'auto').lower() == 'cpu':
        return False
    try:
        import torch
        if not torch.cuda.is_available():
            return False
        # Availability alone does not verify driver and kernel compatibility.
        return (torch.ones(1, device='cuda:0') + 1).item() == 2
    except Exception:
        log.warning('CUDA 初始化失败，自动模式使用 CPU', exc_info=True)
        return False


def gpu_status():
    if not cuda_ready():
        return 'CPU 模式'
    import torch
    try:
        free, total = torch.cuda.mem_get_info(0)
        return f'{torch.cuda.get_device_name(0)} · 显存已用 {(total-free)/2**30:.1f}/{total/2**30:.1f} GiB'
    except RuntimeError:
        return '显存信息暂不可用'


def onnx_session(path, options, cpu=False):
    use_cuda = not cpu and cuda_ready()
    import onnxruntime as ort
    if use_cuda and 'CUDAExecutionProvider' in ort.get_available_providers():
        try:
            session = ort.InferenceSession(path, sess_options=options, providers=[
                ('CUDAExecutionProvider', {'device_id': 0, 'arena_extend_strategy': 'kSameAsRequested'}),
                'CPUExecutionProvider'])
            if 'CUDAExecutionProvider' in session.get_providers():
                log.info('ONNX 使用 CUDAExecutionProvider')
                return session
            log.warning('ONNX 未启用 CUDA，使用 CPU')
        except Exception:
            log.warning('ONNX CUDA 加载失败，回退 CPU', exc_info=True)
    return ort.InferenceSession(path, sess_options=options, providers=['CPUExecutionProvider'])
