"""Decode a full synthetic recording from every camera, no network or sensors."""
import csv
import json
from pathlib import Path
import tempfile
import time
import unittest

import cv2

from capture import Capture
from skills import STAGES, Trial


class RecordingTest(unittest.TestCase):
    def test_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"trial"
            trial = Trial(path, "water", "right", lambda _: "yes")
            names = ("left", "right", "top")
            capture = Capture(path, [n+"=synthetic" for n in names], trial.start_ns)
            trial.capture = capture
            try:
                capture.start()
                capture.frames("start")
                for name,_ in STAGES:
                    trial.call(name)
                    time.sleep(.04)
                capture.frames("end")
            finally:
                capture.close()
            self.assertEqual(capture.errors,{})
            media = path/"media"
            self.assertEqual(len(list(media.glob("*.jpg"))), 66)
            for photo in media.glob("*.jpg"):
                self.assertIsNotNone(cv2.imread(str(photo)))
            for name in names:
                with (media/f"{name}.csv").open() as f:
                    rows = list(csv.DictReader(f))
                reader = cv2.VideoCapture(str(media/f"{name}.mp4"))
                n = 0
                while reader.read()[0]:
                    n += 1
                reader.release()
                self.assertGreater(n,1)
                self.assertEqual(n,len(rows))
                for result in path.glob("*-result.json"):
                    data = json.loads(result.read_text())
                    self.assertLess(data["camera_frames"][name],n)
                    self.assertGreaterEqual(data["duration_ms"],0)


if __name__ == "__main__":
    unittest.main()
