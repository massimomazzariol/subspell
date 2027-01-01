"""What this app uses right now of the graphics card and of the processor, and what all programs use together."""
import ctypes
import logging
import re
import uuid
from collections import Counter, namedtuple
from ctypes import wintypes

QUERY_LIMITED = 0x1000
FORMAT_DOUBLE, NO_CAP, MORE_DATA = 0x200, 0x8000, 0x800007D2
CARD_LOAD = r"\GPU Engine(*)\Utilization Percentage"
# Of each process, and of all together: the memory of the card, and the part of the normal memory it took.
CARD_OWN, CARD_OWN_SHARED = r"\GPU Process Memory(*)\Dedicated Usage", r"\GPU Process Memory(*)\Shared Usage"
CARD_ALL, CARD_ALL_SHARED = r"\GPU Adapter Memory(*)\Dedicated Usage", r"\GPU Adapter Memory(*)\Shared Usage"
INSTANCE = re.compile(r"(?:pid_(\d+)_)?luid_0x([0-9A-F]+)_0x([0-9A-F]+)_phys_\d+(.*)", re.IGNORECASE)
INSIDE_PROCESSOR = 1 << 30  # a card with less memory than this lives from the normal memory
IID_FACTORY = uuid.UUID("7b7166ec-21c7-44ae-b21a-c9ae321ae369").bytes_le
RELEASE, ENUM_ADAPTERS, GET_DESC = 2, 7, 8  # places in the tables of IDXGIFactory and IDXGIAdapter
FULL = 100.
# How much this app takes, all programs together, and how much there is. Work in percent, memory in bytes.
Share = namedtuple("Share", "own all total")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE, *[ctypes.c_void_p] * 4]


class Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS_EX2
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD), *((name, ctypes.c_size_t) for name in (
        "peak", "working", "peak_paged", "paged", "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile", "private")),
        ("private_working", ctypes.c_size_t), ("shared_commit", ctypes.c_uint64)]


class Value(ctypes.Structure):  # PDH_FMT_COUNTERVALUE_ITEM_W
    _fields_ = [("name", wintypes.LPWSTR), ("status", wintypes.DWORD), ("value", ctypes.c_double)]


class Ram(ctypes.Structure):  # MEMORYSTATUSEX
    _fields_ = [("cb", wintypes.DWORD), ("load", wintypes.DWORD), ("total", ctypes.c_uint64), ("free", ctypes.c_uint64),
                ("rest", ctypes.c_uint64 * 5)]


class Card(ctypes.Structure):  # DXGI_ADAPTER_DESC
    _fields_ = [("name", wintypes.WCHAR * 128), ("ids", wintypes.UINT * 4), ("own", ctypes.c_size_t), ("system", ctypes.c_size_t),
                ("shared", ctypes.c_size_t), ("low", wintypes.DWORD), ("high", wintypes.DWORD)]


def memory(pid):
    """Memory only this process holds, without the model files Windows can drop at any time. 0 if it is gone."""
    process = kernel32.OpenProcess(QUERY_LIMITED, False, pid)
    if not process:
        return 0
    c = Counters(cb=ctypes.sizeof(Counters))
    ok = kernel32.K32GetProcessMemoryInfo(process, ctypes.byref(c), c.cb)
    kernel32.CloseHandle(process)
    return c.private_working if ok else 0


def work_times(pid):
    """Processor time of a process so far. 0 if it is gone."""
    process = kernel32.OpenProcess(QUERY_LIMITED, False, pid)
    if not process:
        return 0
    times = (ctypes.c_uint64 * 4)()  # start, end, in Windows, in the program
    ok = kernel32.GetProcessTimes(process, *(ctypes.byref(times, 8 * i) for i in range(4)))
    kernel32.CloseHandle(process)
    return times[2] + times[3] if ok else 0


def cards():
    """{card: (its own memory, normal memory it may take)}"""
    def call(thing, place, *args):
        table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        kinds = [ctypes.c_uint if isinstance(a, int) else ctypes.c_void_p for a in args]
        return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(table[place])(thing, *args)

    found, factory, card = {}, ctypes.c_void_p(), ctypes.c_void_p()
    if ctypes.WinDLL("dxgi").CreateDXGIFactory1(IID_FACTORY, ctypes.byref(factory)):
        return found
    while call(factory, ENUM_ADAPTERS, len(found), ctypes.byref(card)) == 0:
        about = Card()
        call(card, GET_DESC, ctypes.byref(about))
        call(card, RELEASE)
        found[about.high, about.low] = about.own, about.shared
    call(factory, RELEASE)
    return found


class Meter:
    """Asks Windows, like the Task Manager. Work is counted between two calls. Without graphics numbers (an old driver) those stay 0."""

    def __init__(self):
        self.pdh, self.query = ctypes.WinDLL("pdh"), wintypes.HANDLE()
        self.counters, self.cards = {}, cards()
        self.times, self.idle, self.passed = {}, 0, 0
        if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)):
            return logging.warning("Windows gives no graphics numbers")
        for path in (CARD_LOAD, CARD_OWN, CARD_OWN_SHARED, CARD_ALL, CARD_ALL_SHARED):
            counter = wintypes.HANDLE()
            if not self.pdh.PdhAddEnglishCounterW(self.query, path, None, ctypes.byref(counter)):
                self.counters[path] = counter
        self.pdh.PdhCollectQueryData(self.query)

    def _values(self, path):
        """(process or None, card, engine of the card, value)"""
        if path not in self.counters:
            return
        size, count = wintypes.DWORD(0), wintypes.DWORD(0)
        ask = lambda room: self.pdh.PdhGetFormattedCounterArrayW(  # noqa: E731
            self.counters[path], FORMAT_DOUBLE | NO_CAP, ctypes.byref(size), ctypes.byref(count), room) & 0xFFFFFFFF
        if ask(None) != MORE_DATA:
            return
        room = ctypes.create_string_buffer(size.value)
        if ask(room) == 0:
            for item in ctypes.cast(room, ctypes.POINTER(Value))[:count.value]:
                found = INSTANCE.match(item.name)
                if found and item.status in (0, 1):  # valid, or new
                    yield int(found[1]) if found[1] else None, (int(found[2], 16), int(found[3], 16)), found[4], item.value

    def card(self, pids):
        """Work and memory of the card the app uses. While it uses none: of the one with the most memory."""
        if self.counters:
            self.pdh.PdhCollectQueryData(self.query)
        own, shared = Counter(), Counter()
        for path, sums in ((CARD_OWN, own), (CARD_OWN_SHARED, shared)):
            for pid, card, _, value in self._values(path):
                if pid in pids:
                    sums[card] += value
        used = own + shared
        card = max(used, key=used.get) if used else max(self.cards, key=self.cards.get, default=None)
        total, more = self.cards.get(card, (0, 0))
        inside = total < INSIDE_PROCESSOR
        everyone = sum(value for path in (CARD_ALL, CARD_ALL_SHARED)[:1 + inside] for _, where, _, value in self._values(path) if where == card)
        mine, all_ = Counter(), Counter()  # a card is as busy as its busiest engine
        for pid, where, engine, value in self._values(CARD_LOAD):
            if where == card:
                all_[engine] += value
                if pid in pids:
                    mine[engine] += value
        return (Share(max(mine.values(), default=0), max(all_.values(), default=0), FULL),
                Share(own[card] + inside * shared[card], everyone, total + inside * more))

    def processor(self, pids):
        idle, system, program = (ctypes.c_uint64() for _ in range(3))
        kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(system), ctypes.byref(program))  # idle is part of system
        passed, times = system.value + program.value, {pid: work_times(pid) for pid in pids}
        span = passed - self.passed if self.passed else 0
        mine = sum(max(0, t - self.times[pid]) for pid, t in times.items() if pid in self.times)
        work = Share(FULL * mine / span, FULL * (1 - (idle.value - self.idle) / span), FULL) if span > 0 else Share(0, 0, FULL)
        self.times, self.idle, self.passed = times, idle.value, passed
        ram = Ram(cb=ctypes.sizeof(Ram))
        kernel32.GlobalMemoryStatusEx(ctypes.byref(ram))
        return work, Share(sum(map(memory, pids)), ram.total - ram.free, ram.total)

    def read(self, pids):
        """{place: (work, memory)}"""
        pids = set(pids)
        return dict(card=self.card(pids), processor=self.processor(pids))

    def close(self):
        self.pdh.PdhCloseQuery(self.query)
        self.counters = {}
