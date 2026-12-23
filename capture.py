"""Threaded local recording with an acquisition index and stage stills."""
import csv
from pathlib import Path
import threading
import time

import cv2
import numpy as np


class Camera:
    def __init__(self, name, source):
        self.name = name
        self.source = source
        self.close = lambda: None
        if source == "synthetic":
            self.read = self.synthetic
        elif source.startswith("rs:") and source[3:]:
            import pyrealsense2 as rs
            self.pipeline = rs.pipeline()
            config = rs.config()
            config.enable_device(source[3:])
            config.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)
            self.pipeline.start(config)
            self.close = self.pipeline.stop
            self.read = self.realsense
        elif source.isdecimal():
            self.device = cv2.VideoCapture(int(source))
            self.close = self.device.release
            self.read = self.webcam
        else:
            raise ValueError("expected a camera index or rs:SERIAL")

    def synthetic(self):
        img = np.zeros((240, 400, 3), dtype=np.uint8)
        cv2.putText(img, "SYNTHETIC / " + self.name, (18, 55),
                    cv2.FONT_HERSHEY_SIMPLEX, .65, (230,220,140), 2)
        cv2.circle(img, (30 + int(time.monotonic()*100)%340, 150),
                   14, (170,220,60), -1)
        return img

    def realsense(self):
        frame = self.pipeline.wait_for_frames(2000).get_color_frame()
        if not frame:
            raise RuntimeError("no color frame")
        return np.asanyarray(frame.get_data()).copy()

    def webcam(self):
        ok, image = self.device.read()
        if not ok:
            raise RuntimeError("camera read failed")
        return image


class Capture:
    def __init__(self, folder, specs, start_ns, fps=15):
        self.path = Path(folder) / "media"
        self.start_ns = start_ns
        self.fps = fps
        self.done = threading.Event()
        self.threads = {}
        self.latest = {}
        self.errors = {}
        self.specs = {}
        for spec in specs:
            name, source = spec.split("=", 1)
            if name not in ("top","left","right") or name in self.specs:
                raise ValueError("use each of top, left and right at most once")
            self.specs[name] = source

    def stream(self, name, source):
        camera = writer = None
        try:
            camera = Camera(name, source)
            with (self.path / (name+".csv")).open("x", newline="") as f:
                rows = csv.writer(f)
                rows.writerow(["index","unix_ns","elapsed_ms"])
                i = 0
                while not self.done.is_set():
                    tic = time.monotonic()
                    img = camera.read()
                    stamp, wall = time.monotonic_ns(), time.time_ns()
                    h,w = img.shape[:2]
                    if writer is None:
                        size = (w,h)
                        writer = cv2.VideoWriter(str(self.path / (name+".mp4")),
                                                 cv2.VideoWriter_fourcc(*"mp4v"), self.fps, size)
                        if not writer.isOpened():
                            raise RuntimeError("cannot open mp4v writer")
                    if size != (w,h):
                        raise RuntimeError("resolution changed")
                    writer.write(img)
                    rows.writerow([i, wall, (stamp-self.start_ns)/1e6])
                    f.flush()
                    self.latest[name] = (i,stamp,img)
                    i += 1
                    self.done.wait(max(0, 1/self.fps - (time.monotonic()-tic)))
        except Exception as exc:
            self.errors[name] = type(exc).__name__
        finally:
            if writer is not None:
                writer.release()
            if camera is not None:
                camera.close()

    def start(self):
        if not self.specs:
            return
        self.path.mkdir()
        for name, source in self.specs.items():
            th = threading.Thread(target=self.stream,args=(name,source),daemon=True)
            self.threads[name] = th
            th.start()
        end = time.monotonic()+10
        while len(self.latest) < len(self.specs):
            if self.errors or time.monotonic()>end:
                raise RuntimeError(f"missing camera frames {self.errors}")
            time.sleep(.02)

    def frames(self, label=None):
        images, indices = {}, {}
        for name in self.specs:
            i, stamp, img = self.latest[name]
            if self.errors or time.monotonic_ns()-stamp > 2_000_000_000:
                raise RuntimeError("camera unavailable or stale")
            if label and not cv2.imwrite(str(self.path/f"{label}-{name}.jpg"),img):
                raise RuntimeError("photo write failed")
            images[name] = cv2.cvtColor(img,cv2.COLOR_BGR2RGB)
            indices[name] = i
        return images, indices

    def close(self):
        self.done.set()
        for name, th in self.threads.items():
            th.join(4)
            if th.is_alive():
                self.errors[name] = "timeout"
                continue
            reader = cv2.VideoCapture(str(self.path/(name+".mp4")))
            try:
                expected = self.latest.get(name, (-1,))[0]+1
                if not reader.read()[0] or int(reader.get(cv2.CAP_PROP_FRAME_COUNT)) != expected:
                    self.errors[name] = "unreadable_or_incomplete"
            finally:
                reader.release()
