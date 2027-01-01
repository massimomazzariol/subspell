"""Who spoke when: gives each word its voice."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field

from .captions import gap, join


PALETTE = ("#86D8FF", "#FFD28A", "#B4EFA0", "#F1A9DE", "#C4B5FD", "#FFAE91", "#A0EEE3", "#EEEE91")


def overlap(a, b, x, y):
    return max(0.0, min(b, y) - max(a, x))


def choose_speaker(a, b, segments, frontier):
    """Assign only unambiguous intervals; allow conservative trailing-word tolerance."""
    if not (0 <= a < b):
        return None
    # Union overlapping intervals for each speaker instead of double-counting.
    grouped = {}
    for k, x, y in segments:
        grouped.setdefault(k, []).append((x, y))
    scores = {}
    for k, intervals in grouped.items():
        merged = []
        for x, y in sorted(intervals):
            if merged and x <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(y, merged[-1][1]))
            else:
                merged.append((x, y))
        scores[k] = sum(overlap(a, b, x, y) for x, y in merged)
    ranked = sorted(scores.items(), key=lambda p: p[1], reverse=True)
    duration = b - a
    if ranked and ranked[0][1] >= 0.6 * duration:
        winner = ranked[0][0]
        # A word crossing a new turn may have a delayed ASR timestamp.
        late_start = not any(k == winner and x <= a < y for k, x, y in segments)
        earlier_other = any(k != winner and a - .35 <= y <= a for k, x, y in segments)
        if late_start and earlier_other:
            return None
        if len(ranked) == 1 or ranked[1][1] < 0.3 * duration:
            return winner
        return None
    # Wait for the diarizer's right context before extending a previous voice.
    if frontier < b + 0.60:
        return None
    candidates = {k for k, x, y in segments if x <= a and a - .35 <= y <= b and b - y <= .35}
    nearby = {k for k, x, y in segments if overlap(a - .35, b + .12, x, y) > 0}
    if len(candidates) == 1 and nearby <= candidates:
        return next(iter(candidates))
    return None


class Timeline:
    def __init__(self, asr_delay=0.):
        self.asr_delay = asr_delay
        self.lock = threading.Lock()
        self.closed = []
        self.active = []
        self.frontier = 0.0
        self.enabled = True
        self.identities = None
        self.confirmed = {}
        self.revision = 0

    def ingest(self, end, closed, active, verified=None):
        with self.lock:
            self.revision += 1
            self.frontier = end
            if self.confirmed:
                self.confirmed = {key: k for key, k in self.confirmed.items() if key[1] >= end - 30}
            self.closed.extend(closed)
            self.closed = [s for s in self.closed if s[2] >= end - 60]
            self.active = active
            if verified is None:
                self.identities = None
            else:
                keys = {(k, x) for k, x, _ in self.closed + active}
                ids = self.identities or {}
                ids.update({(k, x): identity for k, x, identity in verified})
                self.identities = {key: ids[key] for key in keys if key in ids}

    def disable(self):
        with self.lock:
            self.enabled = False
            self.revision += 1

    def confirm(self, matches):
        with self.lock:
            self.confirmed.update(matches)
            self.revision += 1

    def resolve(self, a, b, text=None):
        with self.lock:
            if not self.enabled:
                return None
            if (text, a) in self.confirmed:
                return self.confirmed[text, a]
            a, b = max(0., a - self.asr_delay), b - self.asr_delay
            segments = [(k, x, y) for k, x, y in self.closed + self.active
                        if x <= b + .12 and y >= a - .35]
            slot = choose_speaker(a, b, segments, self.frontier)
            if self.identities is None or slot is None:
                return slot
            turns = [(overlap(a, b, x, y), x) for k, x, y in segments if k == slot and x <= b]
            return self.identities.get((slot, max(turns)[1])) if turns else None


@dataclass
class TimedWord:
    text: str
    start: float
    end: float
    timeline: Timeline
    speaker: int | None = field(default=None, compare=False)
    revision: int = field(default=-1, compare=False)
    verified: bool = field(default=False, compare=False)

    def __str__(self):
        return self.text

    def resolve(self):
        # Freeze old lines before the worker evicts their supporting segments.
        if self.revision >= 0 and self.timeline.frontier - self.end > 12:
            return self.speaker
        if not self.verified and self.revision != self.timeline.revision:
            self.revision = self.timeline.revision
            self.speaker = self.timeline.resolve(self.start, self.end, self.text)
        return self.speaker


class ColoredLine(str):
    def __new__(cls, runs):
        obj = super().__new__(cls, join([text for text, _ in runs]))
        grouped = []
        for text, speaker in runs:
            if grouped and grouped[-1][1] == speaker:
                grouped[-1] = (grouped[-1][0] + gap(grouped[-1][0], text) + text, speaker)
            else:
                grouped.append((text, speaker))
        obj.runs = tuple(grouped)
        return obj
