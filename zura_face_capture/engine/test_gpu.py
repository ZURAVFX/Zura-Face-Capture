# SPDX-License-Identifier: GPL-3.0-or-later

from contextlib import nullcontext
import os
from types import SimpleNamespace
import unittest
from unittest import mock

from . import gpu, solver


@unittest.skipUnless(os.name == "nt", "Windows backend selection")
class GmrRoutingTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.models = {mode: SimpleNamespace(backend=mock.Mock()) for mode in ("gpu", "cpu")}
        self.open = mock.Mock(side_effect=self.models.__getitem__)

    def progress(self, percent, message, **metadata):
        self.events.append((percent, message, metadata))

    def routed(self, evaluate, *, available=True):
        ctx = nullcontext() if available else None
        with mock.patch.dict(os.environ, {"ZURA_FACE_DEVICE": "auto"}), \
             mock.patch.object(gpu, "nvidia_context", return_value=ctx,
                               side_effect=None if available else gpu.Unavailable()), \
             mock.patch.object(gpu, "adapter_log_start"), \
             mock.patch.object(gpu, "verify_nvidia"):
            return solver.route_gmr(self.open, evaluate, self.progress)

    def test_missing_dxc_uses_cpu(self):
        eval_ = mock.Mock(return_value=["cpu data"])
        self.assertEqual(self.routed(eval_, available=False), (["cpu data"], "CPU"))
        self.open.assert_called_once_with("cpu")
        eval_.assert_called_once_with(self.models["cpu"], "CPU")

    def test_cpu_override_does_not_probe(self):
        with mock.patch.dict(os.environ, {"ZURA_FACE_DEVICE": "cpu"}), \
             mock.patch.object(gpu, "nvidia_context") as probe:
            result = solver.route_gmr(self.open, lambda *_: ["cpu data"], self.progress)
        self.assertEqual(result, (["cpu data"], "CPU"))
        probe.assert_not_called()

    def test_gpu_result_and_cpu_retry_are_not_mixed(self):
        def evaluate(model, device):
            if device == "NVIDIA GPU":
                raise solver.GpuInferenceFailed("fail after previous frames")
            return ["new CPU result from frame 1"]
        trace = mock.Mock(side_effect=evaluate)
        self.assertEqual(self.routed(trace), (["new CPU result from frame 1"], "CPU"))
        self.assertEqual(trace.call_args_list, [
            mock.call(self.models["gpu"], "NVIDIA GPU"), mock.call(self.models["cpu"], "CPU")
        ])
        for model in self.models.values():
            model.backend.close.assert_called_once()
        self.assertTrue(any("unavailable" in message for _, message, _ in self.events))

    def test_successful_gpu_does_not_open_cpu(self):
        self.assertEqual(self.routed(lambda *_: ["gpu data"]), (["gpu data"], "NVIDIA GPU"))
        self.open.assert_called_once_with("gpu")
        self.models["gpu"].backend.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
