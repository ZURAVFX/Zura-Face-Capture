# SPDX-FileCopyrightText: 2026 ZURAVFX
# SPDX-License-Identifier: GPL-3.0-or-later
"""Sample speech from the tracked face crop, without a second detection or identity model."""
import zipfile
import cv2
import numpy as np

class MouthTracker:
    """Track the same face as the solve. Return dimensionless opening and width."""
    def __init__(self, path, landmark_ids):
        from ai_edge_litert.interpreter import Interpreter
        ids = list(landmark_ids)
        self.eyes = [ids.index(i) for i in (10974, 4846)]
        with zipfile.ZipFile(path) as archive:
            model = archive.read("face_landmarks_detector.tflite")
        self.net = Interpreter(model_content=model, num_threads=2)
        self.net.allocate_tensors()
        self.input = self.net.get_input_details()[0]["index"]
        self.output = [v["index"] for v in self.net.get_output_details()]

    def measure(self, rgb, landmarks):
        left, right = landmarks[self.eyes]
        diff = right-left
        width = np.linalg.norm(diff)
        if width < 18 or not np.isfinite(width):
            return None
        direction = diff / width
        down = np.array([-direction[1], direction[0]])
        centre = .5*(left+right) + .32*width*down
        rotation = np.stack([direction,down]) * (256/(width*2.8))
        transform = np.column_stack((rotation,128-rotation @ centre))
        crop = cv2.warpAffine(rgb, transform, (256,256), flags=cv2.INTER_LINEAR)
        self.net.set_tensor(self.input, (crop.astype(np.float32)/255)[None])
        self.net.invoke()
        p = self.net.get_tensor(self.output[0]).reshape(-1,3)
        if not np.isfinite(p).all() or float(self.net.get_tensor(self.output[1]).item()) < 1.:
            return None
        # Verify the mesh still describes the tracked face inside the crop.
        x = p[263] - p[33]
        span = np.linalg.norm(x)
        if not 58 < span < 140 or np.linalg.norm((p[263,:2]+p[33,:2])*.5 - [128,99]) > 30:
            return None
        x /= span
        y = p[152] - p[10]
        y -= x*(x@y)
        y /= max(np.linalg.norm(y),1e-6)
        opening = (p[14]-p[13]) @ y / span
        breadth = (p[291]-p[61]) @ x / span
        if -.05 < opening < .6 and .14 < breadth < 1.25:
            return max(0., float(opening)), float(breadth)
        return None


def tracker(landmark_ids):
    from compliance.verify_models import cache_roots, matches, local_path, SPEECH
    path = local_path(cache_roots(), SPEECH)
    if matches(path, SPEECH):
        return MouthTracker(path, landmark_ids)
    return None


def save(directory, data, fps, strength):
    # Keep a header even when no measurements were reliable. A rebuild then
    # cannot accidentally use an older take's measurements.
    valid = np.flatnonzero(np.isfinite(data).all(axis=1))
    rows = []
    if len(valid) >= max(2,.9*len(data)) and strength > 0:
        from scipy.ndimage import gaussian_filter1d
        clock = np.arange(len(data))
        gap, width = [np.interp(clock,valid,v[valid]) for v in data.T]
        gap = gaussian_filter1d(gap, max(.25, .013*fps), mode="nearest")
        width = gaussian_filter1d(width, max(.25, .025*fps), mode="nearest")
        rows = np.column_stack((clock/fps, np.minimum(.60, gap*strength), width))
    np.savetxt(directory/"speech.csv",rows,delimiter=",",fmt="%.7f",
               header="Seconds,Opening,Width",comments="")
