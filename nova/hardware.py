"""Memoria del equipo y modelo recomendado. Sin dependencias: solo lo que trae Windows."""
from __future__ import annotations

import os
import sys

# Umbrales según las pruebas: 7b actúa mejor, pero necesita memoria para no ir lento.
MODELO_7B_RAM_GB = 16
MODELO_3B_RAM_GB = 8


def ram_gb() -> float:
    """Memoria física total en GB; 0 si no se puede saber."""
    if sys.platform == "win32":
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return round(status.ullTotalPhys / 1024 ** 3, 1)
        return 0.0
    try:
        return round(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1024 ** 3, 1)
    except (ValueError, OSError, AttributeError):
        return 0.0


def recomendado(ram: float) -> str:
    """Modelo de serie para esa memoria. Si no se sabe la memoria, se mantiene el de serie."""
    if ram <= 0:
        return "qwen2.5:7b"
    if ram >= MODELO_7B_RAM_GB:
        return "qwen2.5:7b"
    if ram >= MODELO_3B_RAM_GB:
        return "qwen2.5:3b"
    return "qwen2.5:1.5b"
