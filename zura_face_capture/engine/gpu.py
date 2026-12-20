# SPDX-License-Identifier: GPL-3.0-or-later
"""Process-local NVIDIA WebGPU support for the GMR model only."""

from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import re
import struct


class Unavailable(Exception):
    """The requested path cannot be verified as NVIDIA WebGPU."""


def _x64(path):
    try:
        with path.open("rb") as f:
            header = f.read(64)
            if len(header) != 64 or not header.startswith(b"MZ"):
                return False
            f.seek(struct.unpack_from("<I", header, 60)[0])
            return f.read(6) == b"PE\0\0\x64\x86"
    except OSError:
        return False


def _system():
    buf = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetSystemDirectoryW(buf, len(buf))
    if not 0 < length < len(buf):
        raise Unavailable("Cannot find Windows system directory")
    return Path(buf.value).resolve(strict=True)


def _compiler_dirs(system):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows\CurrentVersion",
                            0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            base = Path(winreg.QueryValueEx(key, "ProgramFilesDir (x86)")[0]).resolve(strict=True)
        root = base / "Windows Kits" / "10" / "bin"
        versions = [p for p in root.iterdir() if re.fullmatch(r"10\.\d+\.\d+\.\d+", p.name)]
        for version in sorted(versions, key=lambda p: tuple(map(int, p.name.split("."))), reverse=True):
            resolved = (version / "x64").resolve()
            if resolved.is_relative_to(base):
                yield resolved
    except OSError:
        pass
    for candidate in (system / "Microsoft-Edge-WebView", system):
        resolved = candidate.resolve()
        if resolved.is_relative_to(system):
            yield resolved


def _dx_pair(system):
    for directory in _compiler_dirs(system):
        pair = tuple((directory / name).resolve() for name in ("dxil.dll", "dxcompiler.dll"))
        if all(p.parent == directory and _x64(p) for p in pair):
            return directory, pair
    raise Unavailable("No trusted 64-bit DirectX shader compiler found")


@contextmanager
def nvidia_context():
    if os.name != "nt" or os.getenv("ZURA_FACE_DEVICE", "auto").lower() == "cpu":
        raise Unavailable("GPU routing disabled or unsupported")
    system = _system()
    # No launch from PATH or current directory; the GPU driver establishes
    # whether an NVIDIA device is available. The delegate log verifies selection.
    driver = (system / "nvcuda.dll").resolve()
    if driver.parent != system or not _x64(driver):
        raise Unavailable("No 64-bit NVIDIA display driver found")
    cuda = ctypes.WinDLL(str(driver), winmode=0x800)
    count = ctypes.c_int()
    if cuda.cuInit(0) or cuda.cuDeviceGetCount(ctypes.byref(count)) or count.value < 1:
        raise Unavailable("No available NVIDIA device")
    directory, pair = _dx_pair(system)
    # Preload both official DLLs only inside this worker. Do not add anything to
    # PATH, install components, or alter the Windows/runtime configuration.
    with os.add_dll_directory(str(directory)):
        dlls = [ctypes.WinDLL(str(dll), winmode=0x900) for dll in pair]
        yield
        del dlls


def adapter_log_start():
    raw = os.getenv("ZURA_FACE_WORKER_LOG", "")
    path = Path(raw)
    if not raw or not path.is_absolute() or not path.is_file():
        raise Unavailable("Cannot verify the selected accelerator")
    return path, path.stat().st_size


def verify_nvidia(backend, trace):
    compiled = backend._compiled_model
    metrics = compiled.get_delegation_metrics()
    nodes = metrics.get("total_node_count", 0)
    if not nodes or not compiled.is_non_cpu_fully_accelerated() or not any(
        a.get("accelerator_name") == "GPU WebGPU" and a.get("delegated_node_count") == nodes
        for a in metrics.get("accelerators", ())
    ):
        raise Unavailable("GMR was not fully delegated to WebGPU")
    log, offset = trace
    with log.open("rb") as f:
        f.seek(offset)
        data = f.read(128 * 1024)
    if not re.search(rb"Selected adapter:[^\r\n]*vendor=nvidia\b", data, re.IGNORECASE):
        raise Unavailable("WebGPU did not confirm an NVIDIA adapter")
