"""What some processes use right now: memory, graphics memory and the graphics card. The numbers of the Windows Task Manager."""
import ctypes
import logging
import re
from ctypes import wintypes

QUERY_LIMITED = 0x1000
FORMAT_DOUBLE, NO_CAP, MORE_DATA = 0x200, 0x8000, 0x800007D2
# Local memory of a graphics card, and for a card inside the processor the part of the normal memory it took.
GRAPHICS_MEMORY = (r"\GPU Process Memory(*)\Dedicated Usage", r"\GPU Process Memory(*)\Shared Usage")
GRAPHICS_LOAD = r"\GPU Engine(*)\Utilization Percentage"
PID = re.compile(r"pid_(\d+)_")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]


class Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS_EX2
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD), *((name, ctypes.c_size_t) for name in (
        "peak", "working", "peak_paged", "paged", "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile", "private")),
        ("private_working", ctypes.c_size_t), ("shared_commit", ctypes.c_uint64)]


class Value(ctypes.Structure):  # PDH_FMT_COUNTERVALUE_ITEM_W
    _fields_ = [("name", wintypes.LPWSTR), ("status", wintypes.DWORD), ("value", ctypes.c_double)]


def memory(pid):
    """Memory only this process holds, without the model files Windows can drop at any time. 0 if it is gone."""
    process = kernel32.OpenProcess(QUERY_LIMITED, False, pid)
    if not process:
        return 0
    c = Counters(cb=ctypes.sizeof(Counters))
    ok = kernel32.K32GetProcessMemoryInfo(process, ctypes.byref(c), c.cb)
    kernel32.CloseHandle(process)
    return c.private_working if ok else 0


class Meter:
    """Asks Windows for the graphics numbers. Without them (an old driver) those stay 0."""

    def __init__(self):
        self.pdh, self.query = ctypes.WinDLL("pdh"), wintypes.HANDLE()
        self.counters = []
        if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)):
            return logging.warning("Windows gives no graphics numbers")
        for path in (*GRAPHICS_MEMORY, GRAPHICS_LOAD):
            counter = wintypes.HANDLE()
            if not self.pdh.PdhAddEnglishCounterW(self.query, path, None, ctypes.byref(counter)):
                self.counters.append((path, counter))
        self.pdh.PdhCollectQueryData(self.query)  # the load is counted between two calls

    def _values(self, counter):
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        ask = lambda room: self.pdh.PdhGetFormattedCounterArrayW(  # noqa: E731
            counter, FORMAT_DOUBLE | NO_CAP, ctypes.byref(size), ctypes.byref(count), room) & 0xFFFFFFFF
        if ask(None) != MORE_DATA:
            return
        room = ctypes.create_string_buffer(size.value)
        if ask(room) == 0:
            for item in ctypes.cast(room, ctypes.POINTER(Value))[:count.value]:
                found = PID.match(item.name)
                if found and item.status in (0, 1):  # valid, or new
                    yield int(found[1]), item.value

    def read(self, pids):
        """{pid: (memory, graphics memory, share of the graphics card in percent)}"""
        graphics, engines = dict.fromkeys(pids, 0.), {pid: [0.] for pid in pids}
        if self.counters:
            self.pdh.PdhCollectQueryData(self.query)
        for path, counter in self.counters:
            for pid, value in self._values(counter):
                if pid in graphics:
                    if path == GRAPHICS_LOAD:
                        engines[pid].append(value)
                    else:
                        graphics[pid] += value
        return {pid: (memory(pid), graphics[pid], min(100., max(engines[pid]))) for pid in pids}

    def close(self):
        self.pdh.PdhCloseQuery(self.query)
        self.counters = []
