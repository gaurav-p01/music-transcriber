# Music Transcriber

Drop in a recording and watch it turn into notes, chords and a playable piano roll.

## Run it

```bash
python -m venv venv
venv\Scripts\activate            # Windows      (Mac/Linux: source venv/bin/activate)
pip install -r requirements.txt
pip install --no-deps basic-pitch        # second step, needed because of its old dependency pins
python -m streamlit run app.py
```
Opens at http://localhost:8501. Click **Try a demo** to see everything work straight away.

Why two install steps: `basic-pitch` pins an old NumPy that has no ready-made build for newer Python
versions, so a normal install tries to compile it and fails. Installing it with `--no-deps` skips that;
everything it needs is already in `requirements.txt`. Python 3.10-3.12 recommended.

## What you get (8 tabs)

| Tab | What it shows |
|---|---|
| **Live player** | Scrolling piano roll with a playhead, a piano keyboard that lights up with the notes, the current and next chord. Switch between the **original** audio and the **transcribed** notes played back. Click or drag to jump, space to play/pause. |
| **Piano roll** | Interactive chart: hover for note, time and confidence; drag to zoom. Colour by confidence or octave, toggle note names and the chord strip. |
| **Spectrogram** | What the audio looks like in musical pitches, with the detected notes drawn on top. |
| **Insights** | Plain-English highlights, a "which notes are used" wheel, notes per octave, how busy the music is, model confidence, most used notes. |
| **Chords** | Progression, time spent on each chord, which-chord-follows-which heatmap, chord list. |
| **Check accuracy** | Type the real chords and get recall, precision and F1, with a row-by-row correct / wrong / missed / extra table. |
| **Tools & export** | Transpose by up to 12 semitones; download MIDI, CSV files, and a full offline HTML report. |
| **How it works** | The pipeline in five steps, credits and limits. |

## How it works

1. **Audio in**: upload, microphone, or a demo clip.
2. **Notes**: Basic Pitch (Spotify's open-source model) returns each note with start, end, pitch and confidence.
3. **Chords**: every 0.5 s the notes sounding together are compared with major / minor (/ 7th) chord shapes; the closest wins, and one-window glitches are smoothed out.
4. **Key and tempo**: the notes used are matched against typical major/minor key patterns; librosa estimates the tempo.
5. **Show and check**: interactive charts, plus a score against chords you provide.

## Files

```
app.py        the interface
engine.py     notes, chords, key, tempo, accuracy check, transposing, MIDI
visuals.py    interactive Plotly charts
player.py     live player (HTML canvas + JavaScript)
report.py     downloadable HTML report
demo/         two synthetic test clips
```

## What is mine and what is not

- **Libraries do:** finding the notes (Basic Pitch, Bittner et al., ICASSP 2022), spectrogram and tempo (librosa),
  MIDI files (pretty_midi), charts (Plotly), web page (Streamlit).
- **Written for this project:** chord naming and smoothing, key finding, single-melody detection, the accuracy
  check and chord-name parsing, transposing, insights, the live player and the report.

## Checked on the included demos

| Clip | Result |
|---|---|
| `progression.wav` (15 chord changes) | all 15 found in the right order: 100% recall, precision and F1 |
| `melody.wav` (one tune) | detected as a single melody; chord names hidden |

Tested in a browser: playback, click-to-seek, switching original/transcribed audio, every tab, and the report
opening offline. A bug where a very narrow drawing element could freeze the player was found and fixed.

These are clean synthetic clips, so real recordings will score lower. For your report, record a few clips
where you know the chords and use the **Check accuracy** tab on each.

## Limits

- Works best on clean piano or guitar. Drums, distortion and dense mixes lower accuracy.
- Only major, minor and optional 7th chords. No sus, dim or slash chords.
- Basic Pitch can add extra notes (overtones) and miss quiet ones. Use the sensitivity sliders.
- **Tempo is a rough guess** and meaningless for music without a steady beat (the demo clip has none).
- The key estimate can be wrong on short clips or clips with few notes.
- A single melody has no chords, so the app detects this and hides chord names.
- Playing back the transcription uses simple synthesised tones, so it sounds basic on purpose.
- mp3 needs a recent libsndfile; convert to wav if it fails.
