"""同一账号同一图源只拉流一次，以单个最新帧供多个监控格订阅，不累计旧帧。"""
import threading
import time
import math
from collections import OrderedDict
from fastapi import HTTPException
from core import store
from utils.video_utils import VideoProcessor

_gate = threading.Lock()
_hubs = {}


class SourceHub:
    def __init__(self, source, loop):
        self.source = source
        self.loop = loop
        self.references = 1
        self.closed = threading.Event()
        self.lock = threading.Lock()
        self.packet = None
        self.error = ''
        self.ended = False
        self.results = OrderedDict()  # 由事件循环访问，同一帧与相同参数复用推理任务。
        self.thread = threading.Thread(target=self._read, daemon=True, name='visual-source')
        self.thread.start()

    def _read(self):
        cap = None
        try:
            processor = VideoProcessor()
            kind = self.source['type']
            url = self.source.get('path') if kind == 'file' else self.source.get('url')
            cap = processor.create_capture(kind, url)
            if cap is None:
                raise ValueError('图源不可达、编码不支持或主机未加入视频白名单')
            import cv2
            fps = cap.get(cv2.CAP_PROP_FPS)
            fps = fps if math.isfinite(fps) and 0 < fps <= 120 else 25
            sequence = 0
            last_frame = time.monotonic()
            while not self.closed.is_set():
                started = time.monotonic()
                ok, frame = cap.read()
                if not ok or frame is None:
                    if kind == 'file' and self.loop:
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        ok, frame = cap.read()
                    if not ok or frame is None:
                        if kind != 'file':
                            if time.monotonic() - last_frame < 8:
                                self.closed.wait(.03)
                                continue
                            raise ValueError('网络视频超过 8 秒未返回新帧，请检查相机连接后重新启动')
                        self.ended = True
                        break
                sequence += 1
                last_frame = time.monotonic()
                with self.lock:
                    self.packet = (sequence, store.now(), time.monotonic(), frame)
                self.closed.wait(max(0, 1 / fps - (time.monotonic() - started)))
        except Exception as error:
            self.error = str(error) if isinstance(error, ValueError) else '视频读取失败，请检查图源连接'
        finally:
            if cap is not None:
                cap.release()

    def latest(self, after=0):
        with self.lock:
            if self.packet is None or self.packet[0] <= after:
                return None
            sequence, timestamp, captured, frame = self.packet
            return sequence, timestamp, captured, frame.copy()


def acquire(owner, source_id, loop=True):
    source = store.get_resource('video:' + source_id)
    if not source or source.get('type') not in ('file', 'rtsp', 'http'):
        raise HTTPException(404, '视频源不存在，请重新选择或上传')
    key = owner, source_id, loop
    with _gate:
        hub = _hubs.get(key)
        if hub is None:
            hub = _hubs[key] = SourceHub(source, loop)
        else:
            hub.references += 1
    return key, hub


def release(key, hub):
    with _gate:
        hub.references -= 1
        if hub.references > 0:
            return
        if _hubs.get(key) is hub:
            _hubs.pop(key)
        hub.closed.set()
    # 远程读取由既有 LatestCapture 的读超时退出；不在 native read 途中强行销毁句柄。
    hub.thread.join(timeout=8)


def active_sources():
    with _gate:
        return len(_hubs)
