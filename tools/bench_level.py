"""Does normalizing the captured copy help the live model when the Windows volume is low?

Streams the same clips at several volumes, untouched or through a leveler. Prints one line per condition.

usage: bench_level.py <leveler,...> [volume,... in dB] [times as many clips] [loud]
"loud" puts loud sound without speech before each clip and lowers the clip, like quiet dialogue after film music.
"""
import json
import sys

import bench_asr as asr  # also finds the packages below
import numpy as np
import soundfile as sf

from bench_score import score, tokens

MODEL, MODE = "nemotron-3.5-asr-streaming-0.6b-Q8_0", "stream:right=3"  # what the app uses
CLIPS = {"de-read": 14, "de-talk": 12, "it-read": 5, "fr-read": 5, "en-real": 6, "no-speech": 12}
VOLUMES_DB = (0, -25, -40, -55)
FRAME, FRAME_S, GLIDE = 320, 0.02, 0.25
LOUD_S, LOUD_DB, QUIET_DB = 12, -18.0, -20.0  # the loud part, and how much lower the clip after it is
CEILING = 0.5  # the limiter keeps raised audio below this peak
# name: (ignore frames below this level, largest gain, start from the first sound's level, target, smallest gain, release s,
# attack s, limiter). Without the limiter peaks are squeezed with tanh, which cost words at sudden onsets.
# "old" is the leveler ported from the original app. "calm" leaves good levels alone and does not pump in pauses.
LEVELERS = {"raw": None, "old": (-62.0, 24.0, False, -23.0, -6.0, 2.5, 0.3, False), "wide": (-90.0, 60.0, True, -23.0, -6.0, 2.5, 0.3, False),
            "calm10": (-90.0, 60.0, True, -35.0, 0.0, 10.0, 0.3, False), "calm30": (-90.0, 60.0, True, -35.0, 0.0, 30.0, 0.3, False),
            "limit": (-90.0, 60.0, True, -35.0, 0.0, 10.0, 0.3, True), "limit5": (-90.0, 60.0, True, -35.0, 0.0, 5.0, 0.3, True), "limit3": (-90.0, 60.0, True, -35.0, 0.0, 3.0, 0.3, True),
            "limitfast": (-90.0, 60.0, True, -35.0, 0.0, 10.0, 0.05, True)}


def level(pcm, floor, most, jump, target, least, release, attack, limiter):
    out, now, gain = pcm.astype("float64"), None if jump else target, 0.0
    for i in range(0, len(out), FRAME):
        frame = out[i:i + FRAME]
        db = 10 * np.log10(np.mean(frame ** 2) + 1e-12)
        if len(frame) == FRAME and db > floor:
            if now is None:
                now, gain = db, np.clip(target - db, least, most)
            now += (db - now) * (1 - np.exp(-FRAME_S / (attack if db > now else release)))
            gain += (np.clip(target - now, least, most) - gain) * GLIDE
        if limiter:
            gain = min(gain, max(0.0, 20 * np.log10(CEILING / (np.abs(frame).max() + 1e-9))))
        g = 10 ** (gain / 20)
        out[i:i + FRAME] = np.tanh(frame * g * 1.1) / 1.1 if g > 1 and not limiter else frame * g
    return out.astype("float32")


def main():
    names = sys.argv[1].split(",")
    volumes = [int(v) for v in sys.argv[2].split(",")] if len(sys.argv) > 2 else VOLUMES_DB
    times = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    cases = [json.loads(line) for line in (asr.BENCH / "cases.jsonl").open(encoding="utf-8")]
    picked = []
    for name, count in CLIPS.items():
        rows = [c for c in cases if c["set"] == name]
        picked += rows[::max(1, len(rows) // (count * times))][:count * times]
    loud = None
    if sys.argv[4:] == ["loud"]:
        picked = [c for c in picked if c["ref"]]
        noise = np.concatenate([sf.read(asr.BENCH / c["wav"], dtype="float32")[0] for c in cases if c["set"] == "no-speech"])
        frames = noise[:len(noise) // FRAME * FRAME].reshape(-1, FRAME)
        frames = frames[np.std(frames, axis=1) > 1e-3][:int(LOUD_S / FRAME_S)]
        loud = np.clip((frames / np.std(frames, axis=1, keepdims=True)).ravel() * np.float32(10 ** (LOUD_DB / 20)), -1, 1)
    session = asr.tc.Model(asr.BENCH / "models" / (MODEL + ".gguf"), backend="vulkan").session()
    for name in names:
        for volume in volumes:
            pairs, invented = [], 0
            for c in picked:
                pcm, _ = sf.read(asr.BENCH / c["wav"], dtype="float32")
                if loud is not None:
                    pcm = np.concatenate([loud, pcm * np.float32(10 ** (QUIET_DB / 20))])
                pcm = pcm * np.float32(10 ** (volume / 20))
                if LEVELERS[name]:
                    pcm = level(pcm, *LEVELERS[name])
                text = asr.stream(session, pcm, None, asr.options(MODE))["text"]
                if c["ref"]:
                    pairs.append((c["ref"], text, c["lang"]))
                else:
                    invented += len(tokens(text, c["lang"]))
            s = score(pairs)
            print(f"RUN {name:5} volume {volume:4} dB  WER {s['wer']:5.1f} ({s['lo']:.1f} to {s['hi']:.1f})  missing {s['d']:3} "
                  f"wrong {s['s']:3} extra {s['i']:3} of {s['n']}  invented without speech {invented}", flush=True)


if __name__ == "__main__":
    probe = np.sin(np.arange(16000 * 3) / 5).astype("float32") * 0.0003
    assert -26 < 20 * np.log10(np.std(level(probe, *LEVELERS["wide"])[:16000])) < -20 and not level(probe * 0, *LEVELERS["wide"]).any()
    burst = np.concatenate([probe, probe * 1000])
    assert np.abs(level(burst, *LEVELERS["limit"])).max() <= CEILING + 1e-6
    main()
