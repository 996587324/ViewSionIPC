"""Live capture with a one-frame buffer: new frames replace stale frames."""
import threading
import cv2


class LatestCapture:
    def __init__(self, source):
        self.capture = cv2.VideoCapture(source, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])
        self.closed = threading.Event()
        self.ready = threading.Condition()
        self.frame = None
        self.dropped = 0
        self.thread = threading.Thread(target=self._read, daemon=True)
        if self.capture.isOpened():
            self.thread.start()

    def _read(self):
        try:
            while not self.closed.is_set():
                ok, frame = self.capture.read()
                if not ok:
                    break
                with self.ready:
                    if self.frame is not None:
                        self.dropped += 1
                    self.frame = frame
                    self.ready.notify_all()
        finally:
            self.closed.set()
            self.capture.release()
            with self.ready:
                self.ready.notify_all()

    def read(self):
        with self.ready:
            self.ready.wait_for(lambda: self.frame is not None or self.closed.is_set(), timeout=1)
            frame, self.frame = self.frame, None
            return frame is not None, frame

    def isOpened(self):
        return not self.closed.is_set() and self.capture.isOpened()

    def get(self, key):
        return self.capture.get(key)

    def release(self):
        self.closed.set()
        with self.ready:
            self.ready.notify_all()
        if self.thread.is_alive():
            self.thread.join(timeout=6)
        else:
            self.capture.release()
