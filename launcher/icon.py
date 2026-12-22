#!/usr/bin/env python3
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.
"""Create an original launcher icon and apply it to a Windows game executable."""

import ctypes
import math
from pathlib import Path
import struct
import zlib


def _chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def icon_png():
    size = 256
    points = []
    for i in range(10):
        angle = -math.pi / 2 + i * math.pi / 5
        radius = 77 if i % 2 == 0 else 34
        points.append((128 + radius * math.cos(angle), 128 + radius * math.sin(angle)))
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            inside = False
            for i, (x1, y1) in enumerate(points):
                x2, y2 = points[(i + 1) % len(points)]
                if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                    inside = not inside
            if inside:
                color = (255, 242, 154, 255)
            elif (x - 128) ** 2 + (y - 128) ** 2 <= 120 ** 2:
                color = (33, 155, 219, 255)
            else:
                color = (0, 0, 0, 0)
            rows.extend(color)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + _chunk(b"IEND", b"")


def write_assets(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    png = icon_png()
    (directory / "launcher.png").write_bytes(png)
    entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png), 22)
    (directory / "launcher.ico").write_bytes(struct.pack("<HHH", 0, 1, 1) + entry + png)


def set_windows_icon(executable, png):
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.BeginUpdateResourceW.argtypes = [wintypes.LPCWSTR, wintypes.BOOL]
    kernel.BeginUpdateResourceW.restype = wintypes.HANDLE
    kernel.UpdateResourceW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                      wintypes.WORD, ctypes.c_void_p, wintypes.DWORD]
    kernel.UpdateResourceW.restype = wintypes.BOOL
    kernel.EndUpdateResourceW.argtypes = [wintypes.HANDLE, wintypes.BOOL]
    kernel.EndUpdateResourceW.restype = wintypes.BOOL
    handle = kernel.BeginUpdateResourceW(str(executable), False)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    group = struct.pack("<HHHBBBBHHIH", 0, 1, 1, 0, 0, 0, 0, 1, 32, len(png), 1)
    try:
        for resource_type, data in ((3, png), (14, group)):
            buf = ctypes.create_string_buffer(data)
            if not kernel.UpdateResourceW(handle, resource_type, 1, 0, buf, len(data)):
                raise ctypes.WinError(ctypes.get_last_error())
    except BaseException:
        kernel.EndUpdateResourceW(handle, True)
        raise
    if not kernel.EndUpdateResourceW(handle, False):
        raise ctypes.WinError(ctypes.get_last_error())
