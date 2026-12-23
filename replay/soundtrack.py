"""An original stereo score and interface cues. No samples, network or speech.

Use an exported English WebVTT file to synchronize with the recording.
Without --vtt, the script uses the nominal 88-second rehearsal timeline.
The WAV is a premaster. Measure loudness after encoding the finished film.
"""
import argparse
from pathlib import Path
import re
import wave

import numpy as np
from scipy import signal

RATE = 48000
PI2 = np.pi * 2
BEATS = np.array([0, 7, 15, 20, 25, 32, 39, 46, 53, 58, 64, 70, 76, 82, 88], float)


def marks(vtt):
    if vtt is None:
        return BEATS.copy()

    def seconds(text):
        h, m, s = text.split(":")
        return int(h) * 3600 + int(m) * 60 + float(s)

    cue = r"(\d\d:\d\d:\d\d\.\d{3})"
    pairs = re.findall(cue + " --> " + cue, vtt.read_text(encoding="utf-8"))
    if len(pairs) != len(BEATS) - 1 or any(a[1] != b[0] for a, b in zip(pairs, pairs[1:])):
        raise ValueError("Expected fourteen continuous cues.")
    t = np.array([seconds(a[0]) for a in pairs] + [seconds(pairs[-1][1])])
    if t[0] or not np.all(np.diff(t) > 3) or t[-1] > 100:
        raise ValueError("Unexpected timing.")
    return t


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def band(x, lo, hi):
    sos = signal.butter(2, [lo, hi], btype="bandpass", fs=RATE, output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


def ramp(t):
    return (0.5 - 0.5 * np.cos(np.pi * np.clip(t, 0, 1))).astype(np.float32)


def clock(sec):
    return np.arange(round(sec * RATE)) / RATE


class Score:
    def __init__(self, times, *, minimal=False):
        self.t = times
        self.rng = np.random.default_rng(170042)
        self.mix = np.zeros((round(times[-1] * RATE), 2), np.float32)
        self.room = np.zeros_like(self.mix)
        self.minimal = minimal

    def place(self, at, y, level, pan=0, send=.22):
        """Equal-power positioning, damped sides and a separate room bus."""
        i = round(at * RATE)
        n = min(len(y), len(self.mix) - i)
        if i < 0 or n <= 0:
            return
        angle = (np.asarray(pan) + 1) * np.pi / 4
        for ch, weight in enumerate((np.cos(angle), np.sin(angle))):
            samples = (level * y * weight)[:n]
            self.mix[i:i + n, ch] += samples
            if send:
                self.room[i:i + n, ch] += send * samples

    def velvet(self, at, note, duration, level, pan):
        # Very slow pitch variation keeps the quiet chord alive.
        t = clock(duration)
        f = hz(note)
        envelope = ramp(t / .95) * ramp((duration - t) / 1.45)
        y = 0
        for detune, amount in ((-.0016, .33), (.0019, .33), (0, .5)):
            phase = PI2 * f * t * (1 + detune) + self.rng.uniform(-2, 2)
            phase += .14 * np.sin(PI2 * .24 * t + pan)
            y += amount * (np.sin(phase) + .18 * np.sin(2 * phase) + .038 * np.sin(3 * phase))
        self.place(at, envelope * y, level, pan, .26)

    def key(self, at, note, level=.16, pan=0, decay=.63):
        """Soft felt attack with a small bell overtone."""
        t = clock(decay * 7)
        phase = PI2 * hz(note) * t
        y = np.zeros_like(t)
        for overtone, loudness, damping in ((1, 1, 1), (2.002, .35, 1.6), (3.006, .12, 2.3),
                                             (4.034, .04, 4), (6.09, .018, 5.8)):
            y += np.sin(phase * overtone) * np.exp(-damping * t / decay) * loudness
        y *= ramp(t / .007) * ramp((t[-1] - t) / .05)
        self.place(at, y, level, pan, .38)

    def glass(self, at, note, pan, gain=.1):
        t = clock(1.4)
        phase = PI2 * hz(note) * t
        y = (np.sin(phase) * np.exp(-t * 5.4) + .22 * np.sin(phase * 2.62) * np.exp(-t * 9)
             + .18 * np.sin(phase * .5) * np.exp(-t * 7.5))
        self.place(at, y * ramp(t / .0035) * ramp((1.4 - t) / .08), gain, pan, .23)

    def tap(self, at, pan=0, gain=.09, low=False):
        t = clock(.12)
        body = np.sin(PI2 * ((330 if low else 650) * t + 1.7 * (1 - np.exp(-t * 80)))) * np.exp(-72 * t)
        tick = band(self.rng.normal(size=t.size), 1350, 4700) * np.exp(-t * 135)
        self.place(at, (body + tick * .92) * ramp(t / .0012), gain, pan, .08)

    def pulse(self, at, freq, gain, tail=.23):
        t = clock(tail * 6)
        phase = PI2 * (freq * t + 1.4 * (1 - np.exp(-t * 49)))
        y = (np.sin(phase) + .24 * np.sin(phase * 2)) * np.exp(-t / tail)
        self.place(at, y * ramp(t / .007) * ramp((t[-1] - t) / .035), gain, 0, .045)

    def air(self, start, duration, left, gain, bright=False):
        t = clock(duration)
        k = t / duration
        z = self.rng.normal(size=len(t))
        y = band(z, 220, 900) * 1.7 + band(z, 1100, 5800 if bright else 3400) * k ** 2
        y *= ramp(k / .81) * ramp((1 - k) / .19)
        self.place(start, y, gain, left * (1 - 2 * k), .34)

    def music(self):
        t = self.t
        chords = [
            (38, 50, 57, 64, 66), (35, 50, 54, 61, 69), (31, 47, 54, 57, 62),
            (33, 45, 52, 59, 62), (38, 50, 57, 64, 66), (35, 47, 54, 57, 62),
            (31, 43, 50, 57, 61), (35, 47, 54, 62, 64), (31, 50, 54, 57, 62),
            (33, 45, 52, 59, 64), (38, 50, 57, 62, 66), (31, 47, 54, 57, 62),
            (33, 45, 52, 57, 64),
            (38, 50, 57, 64, 66),
        ]
        for i, chord in enumerate(chords):
            a = max(0, t[i] - .72)
            if i == 7:
                a = t[i] + 1.18
            b = min(t[i + 1] + 1, t[-1] - .18)
            if i == 6:
                b = t[7] + .04
            for j, (note, gain, pan) in enumerate(zip(chord, (.114, .064, .059, .044, .042),
                                                      (0, -.26, .27, -.55, .51))):
                self.velvet(a + j * .026, note, b - a - j * .026, gain, pan)
            if i not in (0, 7, 13):
                self.pulse(t[i] + .04, hz(chord[0]), .105, .29)
            if self.minimal or i in (0, 7, 13):
                continue
            # A restrained ostinato follows the actual length of each chapter.
            length = t[i + 1] - t[i]
            for j in range(1, round(length * 2)):
                if j % 8 in (3, 7):
                    continue
                f = (j % 4) / 4
                accent = 1 if j % 4 == 0 else .52
                if i in (5, 6):
                    accent *= 1.15
                self.key(t[i] + j * .5, chord[(2, 1, 3, 4)[j % 4]],
                         .043 * accent, .45 - f, .28)
                if j % 4 == 0:
                    self.pulse(t[i] + j * .5, hz(chord[0]), .079, .15)
        # A pair of pitches appears at the discovery, returns at the recheck,
        # then resolves over the final mark.
        for at, note, pan, volume in [
            (.22, 62, -.15, .16), (.64, 69, .32, .095), (1.82, 76, -.19, .075),
            (t[1] + .25, 66, -.21, .12), (t[1] + .83, 73, .15, .084),
            (t[1] + 3.62, 69, .13, .075), (t[1] + 4.62, 64, -.28, .076),
            (t[3] + .64, 64, -.2, .12), (t[3] + 1.15, 71, .21, .084),
            (t[4] + 2.54, 66, .15, .106), (t[4] + 3.04, 69, -.2, .082),
            (t[4] + 4.04, 76, .14, .066), (t[5] + 2.5, 62, -.18, .115),
            (t[5] + 3.2, 61, .11, .073), (t[6] + .35, 59, -.16, .092),
            (t[6] + 1.35, 66, .13, .085), (t[7] + 2.04, 59, -.31, .097),
            (t[7] + 3, 66, .23, .071), (t[8] + 4.1, 62, -.18, .078),
            (t[9] + .28, 64, -.27, .102), (t[9] + .78, 71, .27, .082),
            (t[9] + 2.28, 76, -.21, .081), (t[10] + 2, 69, -.28, .132),
            (t[10] + 2.5, 74, .21, .095), (t[10] + 3, 76, .16, .075),
            (t[11] + 1, 71, -.21, .095), (t[11] + 2, 69, .16, .083),
            (t[12] + 2.3, 69, -.24, .1), (t[12] + 2.76, 76, .2, .085),
            (t[13] + .1, 62, -.09, .16), (t[13] + .48, 69, .17, .12),
            (t[13] + .94, 78, -.24, .094), (t[13] + 1.62, 76, .24, .07),
            (t[13] + 2.12, 74, .05, .126)
        ]:
            self.key(at, note, volume, pan, .88 if at < t[13] else 1.21)

    def effects(self):
        t = self.t
        # Camera approach, two separate jobs, then the interface comes into focus.
        self.pulse(.09, 73.42, .206, .5)
        self.air(.11, 3.46, .66, .112)
        self.air(2.82, 1.87, -.65, .16, True)
        for i in range(9):
            self.tap(.7 + .37 * i - .011 * i ** 2, -.68 + .17 * i, .036)
        self.glass(3.56, 81, -.42, .124)
        self.glass(4.01, 76, .42, .124)
        self.pulse(4.67, 73.42, .158)
        self.tap(4.72, 0, .135, True)
        for index in (1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13):
            length = .79 if index in (1, 6, 9, 13) else .41
            self.air(t[index] - length * .87, length, .57 * (-1) ** index, .075)
            self.tap(t[index] + .092, -.16, .124)
        for i, pair in enumerate(((2, 74), (3, 76), (4, 81), (5, 73), (6, 71),
                                  (8, 71), (9, 76), (10, 78), (11, 81), (12, 86))):
            j, pitch = pair
            self.glass(t[j] + .18, pitch, -.24 if i % 2 else .24, .084)
        for i, delta in ((2, .5), (3, .35), (8, .6), (10, .47), (11, .42)):
            self.tap(t[i] + delta, -.42, .107)
            self.tap(t[i] + delta + .19, .42, .099)
        # The denial has its own dry, short impact and a pocket of quiet.
        self.air(t[7] - 1.15, 1.18, .8, .163, True)
        self.tap(t[7] + .04, -.12, .214, True)
        self.tap(t[7] + .115, .12, .154, True)
        self.pulse(t[7] + .04, 57.1, .315, .177)
        self.key(t[7] + .09, 59, .126, -.12, .173)
        self.key(t[7] + .135, 60, .081, .12, .125)
        self.glass(t[9] + .52, 81, .26, .079)
        self.glass(t[6] + 2.48, 79, .2, .084)
        self.tap(t[6] + 5.16, -.15, .15, True)
        self.glass(t[11] + .54, 86, .22, .07)
        self.tap(t[12] + 2.16, -.43, .15, True)
        self.glass(t[12] + 2.23, 83, -.24, .091)
        self.pulse(t[13] + .12, 73.42, .18, .59)

    def finish(self):
        for ch in (0, 1):
            t = clock(1.9)
            tail = band(self.rng.normal(size=t.size), 190, 5400) * np.exp(-4 * t) * ramp(t / .04)
            tail[:round(.026 * RATE)] = 0
            tail *= .54 / np.sqrt(np.sum(tail ** 2))
            for ms, amplitude in ((33, .19), (57, .11), (84, .08)):
                tail[round((ms + 5 * ch) * RATE / 1000)] += amplitude
            wet = signal.oaconvolve(self.room[:, ch], tail)[:len(self.mix)]
            self.mix[:, ch] = band(self.mix[:, ch] + wet, 33, 16700)
        self.mix[:2400] *= ramp(clock(.05) / .05)[:, None]
        self.mix[-86400:] *= ramp(clock(1.8)[::-1] / 1.8)[:, None]
        if not np.all(np.isfinite(self.mix)):
            raise ValueError("Invalid sample")
        return .77 * self.mix / np.max(np.abs(self.mix))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--vtt", type=Path)
    p.add_argument("--minimal", action="store_true")
    args = p.parse_args()
    score = Score(marks(args.vtt), minimal=args.minimal)
    score.music()
    score.effects()
    data = score.finish()
    dither = score.rng.random(data.shape, dtype=np.float32) - score.rng.random(data.shape, dtype=np.float32)
    pcm = np.rint(data * 32767 + dither).astype("<i2")
    with args.output.open("xb") as raw, wave.open(raw, "wb") as audio:
        audio.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        audio.writeframes(pcm.tobytes())
    print(f"Original stereo score | {len(pcm)/RATE:.3f} s | {RATE} Hz")


if __name__ == "__main__":
    main()
