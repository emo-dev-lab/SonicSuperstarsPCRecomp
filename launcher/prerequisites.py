#!/usr/bin/env python3
# SwitchRecomp - Copyright 2026 MZ Labs
# Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt.
"""Package-manager commands for explicitly approved prerequisites."""

import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys


class VulkanUnavailable(RuntimeError):
    pass


class DotnetUnavailable(ValueError):
    pass


def find_dotnet():
    found = shutil.which("dotnet")
    if found:
        return found
    if sys.platform == "win32" and os.environ.get("ProgramFiles"):
        candidate = Path(os.environ["ProgramFiles"]) / "dotnet" / "dotnet.exe"
        if candidate.is_file():
            return str(candidate)
    return None


def require_dotnet_10():
    dotnet = find_dotnet()
    if not dotnet:
        raise DotnetUnavailable("Vulkan requires the .NET 10 runtime.")
    try:
        result = subprocess.run([dotnet, "--list-runtimes"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, errors="replace", timeout=10,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Timed out checking the installed .NET runtimes.") from exc
    if result.returncode:
        raise ValueError("Could not check the installed .NET runtimes: " + result.stderr.strip())
    if not any(line.startswith("Microsoft.NETCore.App 10.") for line in result.stdout.splitlines()):
        raise DotnetUnavailable("Vulkan requires the .NET 10 runtime.")
    return dotnet


class _ApplicationInfo(ctypes.Structure):
    _fields_ = [("sType", ctypes.c_uint32), ("pNext", ctypes.c_void_p), ("pApplicationName", ctypes.c_char_p),
                ("applicationVersion", ctypes.c_uint32), ("pEngineName", ctypes.c_char_p),
                ("engineVersion", ctypes.c_uint32), ("apiVersion", ctypes.c_uint32)]


class _InstanceInfo(ctypes.Structure):
    _fields_ = [("sType", ctypes.c_uint32), ("pNext", ctypes.c_void_p), ("flags", ctypes.c_uint32),
                ("pApplicationInfo", ctypes.POINTER(_ApplicationInfo)), ("enabledLayerCount", ctypes.c_uint32),
                ("ppEnabledLayerNames", ctypes.c_void_p), ("enabledExtensionCount", ctypes.c_uint32),
                ("ppEnabledExtensionNames", ctypes.c_void_p)]


class _PropertiesPrefix(ctypes.Structure):
    _fields_ = [("apiVersion", ctypes.c_uint32), ("driverVersion", ctypes.c_uint32),
                ("vendorID", ctypes.c_uint32), ("deviceID", ctypes.c_uint32),
                ("deviceType", ctypes.c_uint32), ("deviceName", ctypes.c_char * 256)]


class _QueueFamily(ctypes.Structure):
    _fields_ = [("queueFlags", ctypes.c_uint32), ("queueCount", ctypes.c_uint32),
                ("timestampValidBits", ctypes.c_uint32), ("granularity", ctypes.c_uint32 * 3)]


def require_vulkan_hardware():
    try:
        lib = ctypes.WinDLL("vulkan-1.dll") if sys.platform == "win32" else ctypes.CDLL("libvulkan.so.1")
    except OSError as exc:
        raise VulkanUnavailable("The Vulkan loader is not installed: " + str(exc)) from exc
    try:
        version_fn = lib.vkEnumerateInstanceVersion
        create = lib.vkCreateInstance
        enumerate_devices = lib.vkEnumeratePhysicalDevices
        properties = lib.vkGetPhysicalDeviceProperties
        queues = lib.vkGetPhysicalDeviceQueueFamilyProperties
        destroy = lib.vkDestroyInstance
    except AttributeError as exc:
        raise VulkanUnavailable("The Vulkan loader does not support Vulkan 1.3.") from exc
    version_fn.argtypes = [ctypes.POINTER(ctypes.c_uint32)]
    version_fn.restype = ctypes.c_int32
    create.argtypes = [ctypes.POINTER(_InstanceInfo), ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    create.restype = ctypes.c_int32
    enumerate_devices.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32),
                                  ctypes.POINTER(ctypes.c_void_p)]
    enumerate_devices.restype = ctypes.c_int32
    properties.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    properties.restype = None
    queues.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(_QueueFamily)]
    queues.restype = None
    destroy.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    destroy.restype = None
    required = (1 << 22) | (3 << 12)
    version = ctypes.c_uint32()
    if version_fn(ctypes.byref(version)) != 0 or version.value < required:
        raise VulkanUnavailable("The Vulkan loader does not support Vulkan 1.3.")
    app = _ApplicationInfo(0, None, b"Sonic Superstars Recomp", 1, None, 0, required)
    info = _InstanceInfo(1, None, 0, ctypes.pointer(app), 0, None, 0, None)
    instance = ctypes.c_void_p()
    result = create(ctypes.byref(info), None, ctypes.byref(instance))
    if result != 0:
        raise VulkanUnavailable("Could not initialize Vulkan (error %d)." % result)
    try:
        count = ctypes.c_uint32()
        result = enumerate_devices(instance, ctypes.byref(count), None)
        if result != 0:
            raise VulkanUnavailable("Could not enumerate Vulkan GPUs (error %d)." % result)
        devices = (ctypes.c_void_p * count.value)()
        result = enumerate_devices(instance, ctypes.byref(count), devices)
        if result != 0:
            raise VulkanUnavailable("Could not enumerate Vulkan GPUs (error %d)." % result)
        for device in devices[:count.value]:
            buffer = ctypes.create_string_buffer(4096)
            properties(device, buffer)
            props = _PropertiesPrefix.from_buffer(buffer)
            if props.deviceType not in (1, 2) or props.apiVersion < required:
                continue
            queue_count = ctypes.c_uint32()
            queues(device, ctypes.byref(queue_count), None)
            families = (_QueueFamily * queue_count.value)()
            queues(device, ctypes.byref(queue_count), families)
            if any(f.queueCount and f.queueFlags & 3 == 3 for f in families[:queue_count.value]):
                return props.deviceName.decode("utf-8", errors="replace")
    finally:
        destroy(instance, None)
    raise VulkanUnavailable("No Vulkan 1.3 discrete or integrated GPU with graphics and compute support was found.")


def linux_family(path="/etc/os-release"):
    values = {}
    with Path(path).open(encoding="utf-8") as source:
        for line in source:
            if "=" in line:
                key, value = line.rstrip().split("=", 1)
                if key in ("ID", "ID_LIKE"):
                    values[key] = value.strip().strip("\"'").lower()
    ids = set((values.get("ID", "") + " " + values.get("ID_LIKE", "")).split())
    if ids.intersection(("arch", "cachyos")):
        return "arch"
    if ids.intersection(("ubuntu", "debian")):
        return "debian"
    raise ValueError("Automatic installation supports Arch/CachyOS and Ubuntu/Debian only.")


def install_command(package):
    if package not in ("clang", "dotnet"):
        raise ValueError("Unsupported prerequisite: " + package)
    if sys.platform == "win32":
        manager = shutil.which("winget")
        if not manager:
            raise ValueError("Windows Package Manager (winget) is required for automatic installation.")
        name = "LLVM.LLVM" if package == "clang" else "Microsoft.DotNet.Runtime.10"
        return [manager, "install", "--id", name, "--exact", "--source", "winget", "--interactive",
                "--accept-package-agreements", "--accept-source-agreements"]
    if sys.platform.startswith("linux"):
        family = linux_family()
        pkexec = shutil.which("pkexec")
        manager = shutil.which("pacman" if family == "arch" else "apt-get")
        if not pkexec or not manager:
            raise ValueError("Automatic installation requires pkexec and the distribution package manager.")
        name = "clang" if package == "clang" else "dotnet-runtime-10.0"
        if family == "arch":
            return [pkexec, manager, "-S", "--needed", "--noconfirm", name]
        return [pkexec, manager, "install", "-y", name]
    raise ValueError("Automatic prerequisite installation is supported on Windows and Linux only.")
