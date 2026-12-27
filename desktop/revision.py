"""Put the second version of an utterance in the place of its live words."""
from live_subtitles.diarization_live import Timeline
from live_subtitles.speaker_captions import SpeakerCaptionBuilder


class PlainTimeline(Timeline):
    """Word times without speakers."""


class Builder(SpeakerCaptionBuilder):
    def has_speakers(self):
        return any(w is not None and not isinstance(w.timeline, PlainTimeline) for w in self.meta + self.pending_meta)


def apply(builder, span, words, now):
    """Replace the words spoken within `span` (seconds) by `words` (TimedWord). False: they left the screen."""
    if not words or len(builder.meta) != len(builder.raw):
        return False
    old = [i for i, w in enumerate(builder.meta) if w is not None and span[0] <= (w.start + w.end) / 2 < span[1]]
    rolled = [i for i in old if builder.arrivals[i] is None]
    if rolled:  # a rolled-off row never comes back, but what followed it is still on screen
        edge = builder.meta[rolled[-1]].end
        words = [w for w in words if (w.start + w.end) / 2 >= edge]
        if not words:
            return False
        old = [i for i in old if i > rolled[-1]]
    # Without live words this is a sentence the first model missed: it goes where it was spoken.
    at = old[0] if old else rolled[-1] + 1 if rolled else next((i for i, w in enumerate(builder.meta) if w is not None and w.start >= span[0]), len(builder.raw))
    arrival = builder.arrivals[old[-1]] if old else now
    gone = set(old)
    texts = [w.text for w in words]
    for column, new in ((builder.raw, texts), (builder.shown, texts), (builder.meta, words), (builder.arrivals, [arrival] * len(words))):
        column[:] = column[:at] + new + [v for i, v in enumerate(column[at:], at) if i not in gone]
    builder._place(at)
    builder.last_activity = now  # leave time to read it
    return True


def replace(timed, span, new):
    """The same on a whole transcript of (text, start, end), for the tests."""
    a, b = span
    timed[:] = [w for w in timed if w[1] is None or not a <= (w[1] + w[2]) / 2 < b]
    at = next((i for i, w in enumerate(timed) if w[1] is not None and w[1] >= a), len(timed))
    timed[at:at] = [(str(w), getattr(w, "start", None), getattr(w, "end", None)) for w in new]
