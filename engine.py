"""All the non-visual logic: finding notes, naming chords, key, tempo, evaluation, transposing.

Most of the heavy lifting is done by libraries:
  Basic Pitch  -> notes          librosa -> tempo + spectrogram        pretty_midi -> MIDI files
The parts written for this project are the chord naming, key finding, evaluation and transposing.
"""
import contextlib
import difflib
import io
import os
import re
import tempfile
from math import gcd

import numpy as np
import pretty_midi
import soundfile as sf

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
CHORD_SHAPES = {"": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10)}


def name_of(midi: int) -> str:
    return f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}"


# ------------------------------------------------------------------ audio ---
def load_mono(audio_bytes: bytes, target_sr: int = 22050):
    """Read any supported audio file as mono at 22.05 kHz."""
    data, sr = sf.read(io.BytesIO(audio_bytes), dtype="float32", always_2d=True)
    y = data.mean(axis=1)
    if sr != target_sr:
        from scipy.signal import resample_poly
        g = gcd(int(sr), target_sr)
        y = resample_poly(y, target_sr // g, int(sr) // g).astype(np.float32)
    return y, target_sr


def find_notes(y, sr, onset=0.5, frame=0.3):
    """Basic Pitch: audio -> list of notes (start, end, midi, confidence)."""
    from basic_pitch.inference import predict
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "audio.wav")
        sf.write(path, y, sr)
        with contextlib.redirect_stdout(io.StringIO()):
            _out, _midi, events = predict(path, onset_threshold=onset, frame_threshold=frame)
    notes = [{"start": float(s), "end": float(e), "midi": int(p), "velocity": float(min(max(a, 0), 1))}
             for s, e, p, a, *_ in events]
    notes.sort(key=lambda n: (n["start"], n["midi"]))
    return notes


# ----------------------------------------------------------------- chords ---
def find_chords(notes, duration, window=0.5, use_sevenths=False):
    """Cut the song into short windows, see which notes sound in each, and match a chord shape."""
    shapes = {k: v for k, v in CHORD_SHAPES.items() if use_sevenths or k != "7"}
    candidates = []
    for root in range(12):
        for suffix, steps in shapes.items():
            vec = np.zeros(12)
            vec[[(root + s) % 12 for s in steps]] = 1
            candidates.append((NOTE_NAMES[root] + suffix, vec / np.linalg.norm(vec)))

    labels = []
    for t0 in np.arange(0, duration, window):
        pcs = np.zeros(12)
        for n in notes:
            overlap = min(n["end"], t0 + window) - max(n["start"], t0)
            if overlap > 0:
                pcs[n["midi"] % 12] += overlap * n["velocity"] * (1.3 if n["midi"] < 55 else 1.0)
        if pcs.sum() < 1e-6:
            labels.append("N")
            continue
        pcs /= np.linalg.norm(pcs)
        name, score = max(((nm, float(vec @ pcs)) for nm, vec in candidates), key=lambda x: x[1])
        labels.append(name if score > 0.7 else "N")

    for i in range(1, len(labels) - 1):          # a one-window chord is almost always a glitch
        if labels[i] != labels[i - 1] and labels[i - 1] == labels[i + 1]:
            labels[i] = labels[i - 1]

    chords, i = [], 0
    while i < len(labels):
        j = i
        while j + 1 < len(labels) and labels[j + 1] == labels[i]:
            j += 1
        chords.append({"start": i * window, "end": min((j + 1) * window, duration), "label": labels[i]})
        i = j + 1
    return chords


def chord_names(chords):
    return [c["label"] for c in chords if c["label"] != "N"]


def looks_like_single_melody(notes, duration):
    """If only about 1-2 notes ever sound at once, chord names would be meaningless."""
    counts = [sum(1 for n in notes if n["start"] <= t < n["end"]) for t in np.arange(0.1, duration, 0.1)]
    counts = [c for c in counts if c > 0]
    return bool(counts) and float(np.median(counts)) <= 2.5


# -------------------------------------------------------------- key, tempo ---
_KS_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_KS_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def pitch_class_profile(notes):
    """How much of the music (time x confidence) falls on each of the 12 note names."""
    prof = np.zeros(12)
    for n in notes:
        prof[n["midi"] % 12] += (n["end"] - n["start"]) * n["velocity"]
    return prof


def estimate_key(notes):
    """Compare the note profile with typical major / minor key profiles (Krumhansl-Schmuckler)."""
    prof = pitch_class_profile(notes)
    if prof.sum() <= 0 or np.std(prof) < 1e-9:
        return "unknown", 0.0
    best = ("unknown", -2.0)
    for mode, ref in (("major", _KS_MAJOR), ("minor", _KS_MINOR)):
        for tonic in range(12):
            r = float(np.corrcoef(prof, np.roll(ref, tonic))[0, 1])
            if r > best[1]:
                best = (f"{NOTE_NAMES[tonic]} {mode}", r)
    return best


def estimate_tempo(y, sr):
    """Approximate tempo in BPM (librosa beat tracker), folded into the usual 60-180 range.

    Beat trackers often answer half or double the real tempo, so the result is only a rough guide
    and is meaningless for music without a steady pulse.
    """
    try:
        import librosa
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        bpm = float(np.atleast_1d(tempo)[0])
        if bpm <= 0:
            return None
        while bpm < 60:
            bpm *= 2
        while bpm > 180:
            bpm /= 2
        return bpm
    except Exception:
        return None


# ------------------------------------------------------------ spectrogram ---
def note_spectrogram(y, sr, lo, hi, hop=1024, per_semitone=3):
    """Constant-Q spectrogram (frequency axis in musical pitches), for the 'what the model hears' view."""
    import librosa
    lo, hi = int(lo), int(min(hi, lo + 84))
    n_bins = (hi - lo) * per_semitone + per_semitone
    C = np.abs(librosa.cqt(y, sr=sr, hop_length=hop, fmin=librosa.midi_to_hz(lo),
                           n_bins=n_bins, bins_per_octave=12 * per_semitone))
    db = librosa.amplitude_to_db(C, ref=np.max, top_db=70)
    times = librosa.frames_to_time(np.arange(db.shape[1]), sr=sr, hop_length=hop)
    midi = lo + np.arange(n_bins) / per_semitone
    stride = max(1, db.shape[1] // 1400)           # keep the chart light for long songs
    return db[:, ::stride], times[::stride], midi


# ---------------------------------------------------------- analysis bits ---
def octave_histogram(notes):
    counts = {}
    for n in notes:
        o = n["midi"] // 12 - 1
        counts[o] = counts.get(o, 0) + 1
    return dict(sorted(counts.items()))


def note_density(notes, duration, bin_s=1.0):
    """Notes starting per second, and average confidence, over time."""
    edges = np.arange(0, duration + bin_s, bin_s)
    starts = np.array([n["start"] for n in notes])
    conf = np.array([n["velocity"] for n in notes])
    counts, _ = np.histogram(starts, bins=edges)
    return edges[:-1], counts


def chord_transitions(labels):
    """Count how often each chord is followed by each other chord."""
    uniq = list(dict.fromkeys(labels))
    idx = {c: i for i, c in enumerate(uniq)}
    m = np.zeros((len(uniq), len(uniq)), dtype=int)
    for a, b in zip(labels, labels[1:]):
        m[idx[a], idx[b]] += 1
    return uniq, m


def chord_time_share(chords):
    share = {}
    for c in chords:
        if c["label"] != "N":
            share[c["label"]] = share.get(c["label"], 0.0) + (c["end"] - c["start"])
    return dict(sorted(share.items(), key=lambda kv: -kv[1]))


def top_notes(notes, k=8):
    agg = {}
    for n in notes:
        a = agg.setdefault(n["midi"], {"count": 0, "time": 0.0})
        a["count"] += 1
        a["time"] += n["end"] - n["start"]
    rows = [{"note": name_of(m), "times played": a["count"], "total seconds": round(a["time"], 2)}
            for m, a in agg.items()]
    return sorted(rows, key=lambda r: -r["total seconds"])[:k]


def insights(notes, chords, duration, key, bpm, single_melody):
    """A few plain-English sentences about the music."""
    out = []
    prof = pitch_class_profile(notes)
    if prof.sum() > 0:
        order = np.argsort(prof)[::-1]
        out.append(f"The most used note name is **{NOTE_NAMES[order[0]]}** "
                   f"({prof[order[0]] / prof.sum():.0%} of the music), followed by "
                   f"**{NOTE_NAMES[order[1]]}** and **{NOTE_NAMES[order[2]]}**.")
    lo, hi = min(n["midi"] for n in notes), max(n["midi"] for n in notes)
    out.append(f"Notes span **{name_of(lo)} to {name_of(hi)}** ({(hi - lo) / 12:.1f} octaves).")
    out.append(f"The music sounds closest to **{key[0]}**." if key[0] != "unknown" else "The key is unclear.")
    if single_melody:
        out.append("Only one or two notes sound at a time, so this is a **single melody**, not chords.")
    else:
        names = chord_names(chords)
        if names:
            top = max(set(names), key=names.count)
            out.append(f"**{len(names)}** chord changes with **{len(set(names))}** different chords. "
                       f"The most frequent chord is **{top}**.")
    busiest = max(notes, key=lambda n: n["end"] - n["start"])
    out.append(f"The longest note is **{name_of(busiest['midi'])}**, held for "
               f"{busiest['end'] - busiest['start']:.1f} s.")
    if bpm:
        out.append(f"Estimated tempo is about **{bpm:.0f} BPM** (a rough estimate).")
    return out


# ------------------------------------------------------------- evaluation ---
_FLATS = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#", "Cb": "B", "Fb": "E"}


def normalize_chord(token: str, triads_only: bool = True) -> str:
    """Turn the many ways of writing a chord into our labels, e.g. 'Bbmin' -> 'A#m', 'Dbmaj7' -> 'C#'.

    triads_only=True ignores 7ths, sus and other extensions (compare 'Am7' as 'Am').
    triads_only=False keeps a plain dominant 7th ('G7') because the app can detect those.
    """
    t = token.strip()
    m = re.match(r"^([A-Ga-g])([#b]?)(.*)$", t)
    if not m:
        return t
    root = _FLATS.get(m.group(1).upper() + m.group(2), m.group(1).upper() + m.group(2))
    low = m.group(3).lower()
    minor = bool(re.match(r"^(m(?!aj)|min|-)", low))
    if minor:
        suffix = "m"
    elif not triads_only and "7" in low and "maj" not in low:
        suffix = "7"
    else:
        suffix = ""
    return root + suffix


def parse_progression(text: str, triads_only: bool = True):
    tokens = re.split(r"[\s,;|>\-\u2013\u2014\u2192]+", text.strip())
    seq = [normalize_chord(t, triads_only) for t in tokens if t.strip()]
    return [c for i, c in enumerate(seq) if i == 0 or c != seq[i - 1]]   # collapse repeats


def simplify_detected(labels, triads_only: bool = True):
    """Apply the same simplification to the detected chords, then collapse repeats."""
    seq = [normalize_chord(l, triads_only) for l in labels]
    return [c for i, c in enumerate(seq) if i == 0 or c != seq[i - 1]]


def evaluate_progression(detected, truth):
    """Align the detected chord sequence with the known one and score it."""
    sm = difflib.SequenceMatcher(None, detected, truth, autojunk=False)
    rows, matched = [], 0
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            matched += i2 - i1
            rows += [{"expected": truth[j], "detected": detected[i], "result": "correct"}
                     for i, j in zip(range(i1, i2), range(j1, j2))]
        elif op == "replace":
            k = max(i2 - i1, j2 - j1)
            for x in range(k):
                rows.append({"expected": truth[j1 + x] if j1 + x < j2 else "-",
                             "detected": detected[i1 + x] if i1 + x < i2 else "-",
                             "result": "wrong"})
        elif op == "delete":
            rows += [{"expected": "-", "detected": detected[i], "result": "extra"} for i in range(i1, i2)]
        elif op == "insert":
            rows += [{"expected": truth[j], "detected": "-", "result": "missed"} for j in range(j1, j2)]
    recall = matched / len(truth) if truth else 0.0
    precision = matched / len(detected) if detected else 0.0
    f1 = 2 * precision * recall / (precision + recall) if matched else 0.0
    return {"rows": rows, "matched": matched, "recall": recall, "precision": precision, "f1": f1,
            "n_truth": len(truth), "n_detected": len(detected)}


# -------------------------------------------------------- transpose, MIDI ---
def transpose_label(label: str, semitones: int) -> str:
    if label == "N":
        return label
    m = re.match(r"^([A-G]#?)(.*)$", label)
    if not m:
        return label
    return NOTE_NAMES[(NOTE_NAMES.index(m.group(1)) + semitones) % 12] + m.group(2)


def transpose_chords(chords, semitones):
    return [dict(c, label=transpose_label(c["label"], semitones)) for c in chords]


def transpose_notes(notes, semitones):
    return [dict(n, midi=min(max(n["midi"] + semitones, 0), 127)) for n in notes]


def build_midi(notes, chords=None) -> bytes:
    """Notes (and optional block chords on a second track) -> a .mid file."""
    pm = pretty_midi.PrettyMIDI()
    lead = pretty_midi.Instrument(program=0, name="Notes")
    for n in notes:
        lead.notes.append(pretty_midi.Note(velocity=int(40 + 87 * n["velocity"]), pitch=int(n["midi"]),
                                           start=float(n["start"]), end=float(max(n["end"], n["start"] + 0.02))))
    pm.instruments.append(lead)
    if chords:
        pad = pretty_midi.Instrument(program=0, name="Chords")
        for c in chords:
            m = re.match(r"^([A-G]#?)(.*)$", c["label"])
            if not m or m.group(2) not in CHORD_SHAPES:
                continue
            root = 48 + NOTE_NAMES.index(m.group(1))
            for step in CHORD_SHAPES[m.group(2)]:
                pad.notes.append(pretty_midi.Note(velocity=60, pitch=root + step,
                                                  start=float(c["start"]), end=float(c["end"])))
        pm.instruments.append(pad)
    buf = io.BytesIO()
    pm.write(buf)
    return buf.getvalue()


def synth_wav(midi_bytes: bytes, fs: int = 11025) -> bytes:
    """Play the notes back as simple tones so the transcription can be heard."""
    pm = pretty_midi.PrettyMIDI(io.BytesIO(midi_bytes))
    audio = pm.synthesize(fs=fs)
    audio = audio / max(float(np.max(np.abs(audio))), 1e-9) * 0.8
    buf = io.BytesIO()
    sf.write(buf, audio, fs, format="WAV", subtype="PCM_16")
    return buf.getvalue()
