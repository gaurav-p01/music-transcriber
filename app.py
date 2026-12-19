"""Music Transcriber: audio in, notes and chords out.      streamlit run app.py

app.py        the interface (this file)
engine.py     notes, chords, key, tempo, accuracy check, transposing
visuals.py    interactive Plotly charts
player.py     live player with scrolling piano roll and keyboard
report.py     downloadable HTML report
"""
import glob
import hashlib
import html
import mimetypes
import os

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import engine as E
import visuals as V
from player import player_html
from report import build_report

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO_TRUTH = {"progression.wav": "C Am F G C G Am F Dm G Em Am F G C"}
DEMO_LABEL = {"progression.wav": "Chord progression (C Am F G ...)", "melody.wav": "Single melody (C major tune)"}

st.set_page_config(page_title="Music Transcriber", page_icon="🎹", layout="wide")

st.markdown("""
<style>
  .block-container { padding-top: 1.6rem; max-width: 1180px; }
  .hero { position:relative; overflow:hidden; border-radius:22px; padding:30px 34px 28px; color:#fff; margin-bottom:18px;
          background: linear-gradient(120deg,#1f4fd0 0%,#2f6fed 45%,#7ea2ff 100%); box-shadow:0 10px 30px rgba(47,111,237,.28); }
  .hero h1 { margin:0; font-size:38px; letter-spacing:-0.025em; color:#fff; padding:0; }
  .hero p { margin:6px 0 14px; font-size:16.5px; opacity:.93; max-width:640px; }
  .hero .tag { display:inline-block; background:rgba(255,255,255,.18); border:1px solid rgba(255,255,255,.28);
               padding:4px 12px; border-radius:999px; font-size:13px; margin-right:8px; backdrop-filter: blur(4px); }
  .eq { position:absolute; right:34px; bottom:0; display:flex; align-items:flex-end; gap:6px; height:100px; opacity:.5; }
  .eq span { width:9px; background:#fff; border-radius:5px 5px 0 0; animation: bounce 1.3s ease-in-out infinite; }
  @keyframes bounce { 0%,100% { height:16px } 50% { height:92px } }
  @media (prefers-reduced-motion: reduce) { .eq span { animation:none; height:50px } }
  @media (max-width: 800px) { .eq { display:none } .hero h1 { font-size:30px } }
  .stats { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin:6px 0 18px; }
  .stat { background:#fff; border:1px solid #e4e9f2; border-radius:16px; padding:14px 16px; box-shadow:0 2px 10px rgba(30,60,120,.05); }
  .stat .ic { font-size:18px; } .stat .l { color:#6b778c; font-size:12.5px; margin-top:2px; }
  .stat .v { font-size:24px; font-weight:750; letter-spacing:-0.01em; color:#16327a; line-height:1.15; }
  .stat .s { color:#8a96ab; font-size:12px; margin-top:2px; }
  .chip { display:inline-block; padding:6px 14px; margin:3px 4px 3px 0; border-radius:999px; background:#dbe6fd; color:#12306b; font-weight:650; font-size:15px; }
  .chip.alt { background:#fff0e4; color:#9a4a10; }
  .note-card { background:#f6f9ff; border:1px solid #dbe6fd; border-radius:14px; padding:14px 18px; margin:8px 0 14px; }
  .note-card li { margin:5px 0; }
  .step { background:#fff; border:1px solid #e4e9f2; border-radius:16px; padding:16px 18px; height:100%; box-shadow:0 2px 10px rgba(30,60,120,.05); }
  .step .n { width:30px; height:30px; border-radius:50%; background:#2f6fed; color:#fff; font-weight:700; display:flex; align-items:center; justify-content:center; margin-bottom:8px; }
  .step b { color:#16327a; } .step p { margin:4px 0 0; color:#51607a; font-size:14.5px; }
  .hint { color:#6b778c; font-size:14px; }
  .stTabs [data-baseweb="tab"] { font-weight:600; }
  div[data-testid="stMetric"] { background:#f6f9ff; border-radius:14px; padding:12px 16px; }
</style>
<div class="hero">
  <h1>🎹 Music Transcriber</h1>
  <p>Drop in a recording and watch it turn into notes, chords and a playable piano roll.</p>
  <span class="tag">Basic Pitch AI</span><span class="tag">Interactive piano roll</span><span class="tag">Accuracy check</span>
  <div class="eq"><span style="animation-delay:-.2s"></span><span style="animation-delay:-.9s"></span><span style="animation-delay:-.5s"></span>
  <span style="animation-delay:-1.1s"></span><span style="animation-delay:-.3s"></span><span style="animation-delay:-.7s"></span>
  <span style="animation-delay:-1.2s"></span><span style="animation-delay:-.4s"></span></div>
</div>
""", unsafe_allow_html=True)


# ------------------------------------------------------------------ cached ---
@st.cache_data(show_spinner="Listening to the music...")
def analyse(audio_bytes, onset, frame):
    y, sr = E.load_mono(audio_bytes)
    notes = E.find_notes(y, sr, onset, frame)
    return y, sr, notes, E.estimate_tempo(y, sr)


@st.cache_data(show_spinner=False)
def make_spectrogram(_y, sr, audio_key, lo, hi):
    return E.note_spectrogram(_y, sr, lo, hi)


@st.cache_data(show_spinner=False)
def make_synth(midi_bytes):
    return E.synth_wav(midi_bytes)


def card(icon, label, value, sub=""):
    return (f'<div class="stat"><div class="ic">{icon}</div><div class="l">{html.escape(label)}</div>'
            f'<div class="v">{html.escape(str(value))}</div><div class="s">{html.escape(sub)}</div></div>')


def chips(labels, alt=False):
    return "".join(f'<span class="chip{" alt" if alt else ""}">{html.escape(l)}</span>' for l in labels)


# ----------------------------------------------------------------- sidebar ---
with st.sidebar:
    st.header("⚙️ Settings")
    window = st.select_slider("Chord detail", options=[0.25, 0.5, 1.0, 2.0], value=0.5,
                              format_func=lambda v: f"{v:g} s",
                              help="How often the app checks which chord is playing.")
    sevenths = st.checkbox("Also detect 7th chords", value=False)
    with st.expander("Note sensitivity"):
        onset = st.slider("Onset threshold", 0.1, 0.9, 0.5, 0.05, help="Higher = fewer, more certain notes.")
        frame = st.slider("Length threshold", 0.1, 0.9, 0.3, 0.05)
    st.markdown("---")
    st.caption("Works best on clean piano or guitar. Full bands and heavy vocals are harder.")

# ------------------------------------------------------------------- input ---
source, name = None, None
t_up, t_rec, t_demo = st.tabs(["📁 Upload", "🎙 Record", "✨ Try a demo"])
with t_up:
    f = st.file_uploader("Drop a wav, flac, ogg or mp3 file", type=["wav", "flac", "ogg", "mp3"],
                         label_visibility="collapsed")
    if f is not None:
        source, name = f.getvalue(), f.name
with t_rec:
    if hasattr(st, "audio_input"):
        r = st.audio_input("Record a short clip")
        if r is not None:
            source, name = r.getvalue(), "recording.wav"
    else:
        st.info("Update Streamlit to use the recorder: `pip install -U streamlit`")
with t_demo:
    demos = sorted(glob.glob(os.path.join(HERE, "demo", "*.wav")),
                   key=lambda p: ("progression" not in os.path.basename(p), p))
    pick = st.selectbox("Demo clip", [os.path.basename(d) for d in demos],
                        format_func=lambda s: DEMO_LABEL.get(s, s))
    if st.button("Transcribe this clip", type="primary"):
        st.session_state["demo"] = pick
    if st.session_state.get("demo") == pick:
        with open(os.path.join(HERE, "demo", pick), "rb") as fh:
            source, name = fh.read(), pick

if source is None:
    st.info("Pick a file, record a clip, or try a demo to begin.")
    st.stop()

# ---------------------------------------------------------------- analysis ---
try:
    y, sr, notes, bpm = analyse(source, onset, frame)
except Exception as exc:
    st.error(f"Sorry, this file could not be processed: {exc}")
    st.stop()

if not notes:
    st.warning("No notes were found. Try a louder or clearer recording, or lower the thresholds in Settings.")
    st.audio(source)
    st.stop()

duration = len(y) / sr
audio_key = hashlib.md5(source).hexdigest()
single_melody = E.looks_like_single_melody(notes, duration)
chords = [] if single_melody else E.find_chords(notes, duration, window, sevenths)
names = E.chord_names(chords)
key = E.estimate_key(notes)
lo_n, hi_n = min(n["midi"] for n in notes), max(n["midi"] for n in notes)
midi_bytes = E.build_midi(notes, chords)

st.subheader(f"🎧 {name}")
st.markdown('<div class="stats">' + "".join([
    card("⏱", "Length", f"{duration:.1f} s"),
    card("🎵", "Notes found", len(notes), f"{E.name_of(lo_n)} to {E.name_of(hi_n)}"),
    card("🔑", "Key", key[0], f"match {key[1]:.0%}" if key[0] != "unknown" else ""),
    card("🥁", "Tempo", f"{bpm:.0f} BPM" if bpm else "n/a", "rough guess"),
    card("🎸", "Chord changes", "n/a" if single_melody else len(names),
         "single melody" if single_melody else f"{len(set(names))} different"),
]) + "</div>", unsafe_allow_html=True)

(t_play, t_roll, t_spec, t_ins, t_chords, t_eval, t_tools, t_how) = st.tabs(
    ["▶ Live player", "🎼 Piano roll", "🌈 Spectrogram", "📊 Insights", "🎸 Chords",
     "✅ Check accuracy", "🧰 Tools & export", "ℹ️ How it works"])

# ------------------------------------------------------------ live player ---
with t_play:
    mime = mimetypes.guess_type(name or "")[0] or "audio/wav"
    syn = make_synth(midi_bytes) if duration <= 240 else None
    page = player_html(notes, chords, duration, source, mime, syn, melody=single_melody)
    if hasattr(st, "iframe"):
        st.iframe(page, height=585)
    else:
        components.html(page, height=585)
    st.caption("Press play and watch the notes light up on the keyboard. Switch to **Transcribed** to hear the "
               "detected notes played back and compare them with the original.")

# -------------------------------------------------------------- piano roll ---
with t_roll:
    c1, c2, c3 = st.columns([2, 1, 1])
    color_by = c1.radio("Colour notes by", ["Confidence", "Octave"], horizontal=True)
    show_names = c2.toggle("Note names", value=True)
    show_chords = c3.toggle("Chord strip", value=True, disabled=single_melody)
    st.plotly_chart(V.piano_roll(notes, chords, duration, color_by, show_names, show_chords),
                    width="stretch", config={"displaylogo": False})
    st.caption("Hover a note for details. Drag to zoom, double-click to reset. "
               "Darker notes are ones the model is more sure about.")

# ------------------------------------------------------------- spectrogram ---
with t_spec:
    show_overlay = st.toggle("Draw detected notes on top", value=True)
    spec = make_spectrogram(y, sr, audio_key, max(lo_n - 3, 24), min(hi_n + 3, 108))
    st.plotly_chart(V.spectrogram_view(*spec, notes, show_overlay), width="stretch",
                    config={"displaylogo": False})
    st.caption("This is what the audio looks like: time across, musical pitch up, darker = louder. The orange "
               "lines are the notes the model decided were being played. Bright blobs without an orange line are "
               "overtones (extra frequencies every instrument produces), which the model usually ignores.")

# ---------------------------------------------------------------- insights ---
with t_ins:
    lines = E.insights(notes, chords, duration, key, bpm, single_melody)
    st.markdown('<div class="note-card"><b>Highlights</b><ul>' +
                "".join(f"<li>{html.escape(l).replace('**', '')}</li>" for l in lines) + "</ul></div>",
                unsafe_allow_html=True)
    a, b = st.columns(2)
    a.plotly_chart(V.pitch_class_wheel(notes), width="stretch", config={"displaylogo": False})
    b.plotly_chart(V.octave_chart(notes), width="stretch", config={"displaylogo": False})
    st.plotly_chart(V.activity_chart(notes, duration), width="stretch", config={"displaylogo": False})
    c, d = st.columns([3, 2])
    c.plotly_chart(V.confidence_chart(notes), width="stretch", config={"displaylogo": False})
    d.markdown("**Most used notes**")
    d.dataframe(pd.DataFrame(E.top_notes(notes)), hide_index=True, width="stretch")

# ------------------------------------------------------------------ chords ---
with t_chords:
    if single_melody:
        st.info("This looks like a **single melody** (only one or two notes at a time), so chord names would "
                "not mean anything. Look at the piano roll for the notes instead.")
    elif not names:
        st.info("No clear chords were found in this clip.")
    else:
        st.markdown("**Progression**")
        st.markdown(chips(names), unsafe_allow_html=True)
        a, b = st.columns(2)
        a.plotly_chart(V.chord_share_chart(chords), width="stretch", config={"displaylogo": False})
        fig = V.transition_heatmap(names)
        if fig is not None:
            b.plotly_chart(fig, width="stretch", config={"displaylogo": False})
        st.markdown("**Chord list**")
        st.dataframe(pd.DataFrame([{"chord": c["label"], "start (s)": round(c["start"], 2),
                                    "end (s)": round(c["end"], 2), "length (s)": round(c["end"] - c["start"], 2)}
                                   for c in chords if c["label"] != "N"]),
                     hide_index=True, width="stretch", height=260)

# ----------------------------------------------------------- check accuracy ---
evaluation = None
with t_eval:
    st.markdown("Type the chords you **know** are in the song and the app will compare them with what it found. "
                "This is how you measure how good the transcription really is.")
    if single_melody:
        st.info("Chord checking needs a clip with chords. Try the chord progression demo.")
    else:
        default = DEMO_TRUTH.get(name, "")
        truth_text = st.text_area("Known chords (separate with spaces, commas or arrows)", value=default,
                                  key=f"truth_{name}", placeholder="C Am F G C G Am F ...", height=90)
        if default:
            st.caption("The true chords of this demo clip are pre-filled. Change one to see how the score reacts.")
        triads = st.checkbox("Ignore 7ths and extensions (compare Am7 as Am)", value=True)
        truth = E.parse_progression(truth_text, triads)
        if truth:
            detected = E.simplify_detected(names, triads)
            evaluation = E.evaluate_progression(detected, truth)
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Real chords found", f"{evaluation['recall']:.0%}",
                      help="Share of the real chords the app found, in the right order (recall).")
            m2.metric("Detections right", f"{evaluation['precision']:.0%}",
                      help="Share of the app's chords that were correct (precision).")
            m3.metric("F1 score", f"{evaluation['f1']:.0%}", help="One number combining the two.")
            m4.metric("Chords", f"{evaluation['matched']} / {evaluation['n_truth']}")
            rows = pd.DataFrame(evaluation["rows"])
            tint = {"correct": "background-color:#eaf7ee", "wrong": "background-color:#fdeceb",
                    "missed": "background-color:#fdeceb", "extra": "background-color:#fff5e0"}
            st.dataframe(rows.style.apply(lambda r: [tint[r["result"]]] * len(r), axis=1),
                         hide_index=True, width="stretch")
            st.caption("**correct** = same chord in the same place. **wrong** = a different chord was found. "
                       "**missed** = a real chord the app did not find. **extra** = a chord the app invented.")
        else:
            st.caption("Enter the real chords above to see a score.")

# ------------------------------------------------------------ tools, export ---
with t_tools:
    st.markdown("#### 🎚 Transpose")
    semis = st.slider("Shift by semitones", -12, 12, 0, help="+2 = up one whole tone")
    if semis:
        st.markdown(f"**Key:** {key[0]}  →  **{E.transpose_label(key[0].split()[0], semis)} {key[0].split()[-1]}**"
                    if key[0] != "unknown" else "Key unknown")
        if names:
            st.markdown("Original")
            st.markdown(chips(names), unsafe_allow_html=True)
            st.markdown("Transposed")
            st.markdown(chips(E.chord_names(E.transpose_chords(chords, semis)), alt=True), unsafe_allow_html=True)
    else:
        st.caption("Move the slider to shift all notes and chords up or down.")
    shifted = E.transpose_notes(notes, semis)
    shifted_chords = E.transpose_chords(chords, semis)

    st.markdown("#### ⬇ Downloads")
    d1, d2, d3, d4 = st.columns(4)
    d1.download_button("MIDI file", E.build_midi(shifted, shifted_chords),
                       file_name=f"transcription{'_' + format(semis, '+d') if semis else ''}.mid", mime="audio/midi")
    d2.download_button("Notes (CSV)", pd.DataFrame(
        [{"start": round(n["start"], 3), "end": round(n["end"], 3), "note": E.name_of(n["midi"]),
          "midi": n["midi"], "confidence": round(n["velocity"], 2)} for n in shifted]).to_csv(index=False),
        file_name="notes.csv", mime="text/csv")
    d3.download_button("Chords (CSV)", pd.DataFrame(shifted_chords, columns=["start", "end", "label"]).to_csv(index=False),
                       file_name="chords.csv", mime="text/csv", disabled=single_melody)
    if d4.button("Build full report"):
        with st.spinner("Building report..."):
            sp = make_spectrogram(y, sr, audio_key, max(lo_n - 3, 24), min(hi_n + 3, 108))
            st.session_state["report"] = (audio_key, build_report(
                name, notes, chords, duration, key, bpm, single_melody,
                E.insights(notes, chords, duration, key, bpm, single_melody), sp, evaluation))
    rep = st.session_state.get("report")
    if rep and rep[0] == audio_key:
        st.download_button("⬇ Download report (HTML)", rep[1], file_name="transcription_report.html",
                           mime="text/html", type="primary")
        st.caption("A single file with all the charts. Open it in any browser, no internet needed. "
                   "Great for attaching to a submission.")

# ------------------------------------------------------------ how it works ---
with t_how:
    st.markdown("#### From sound to notes in five steps")
    steps = [("1", "Audio in", "Your file or microphone recording is turned into a list of numbers (the sound wave)."),
             ("2", "Find the notes", "<b>Basic Pitch</b>, an AI model from Spotify, listens and returns each note with start, end, pitch and a confidence score."),
             ("3", "Name the chords", "Every half second the notes sounding together are compared with major, minor and 7th chord shapes. The closest wins."),
             ("4", "Key and tempo", "The notes used are matched against typical major and minor key patterns. A beat tracker estimates the tempo."),
             ("5", "Show and check", "Everything is drawn as interactive charts, and you can score the chords against the real ones.")]
    cols = st.columns(5)
    for col, (n, title, text) in zip(cols, steps):
        col.markdown(f'<div class="step"><div class="n">{n}</div><b>{title}</b><p>{text}</p></div>',
                     unsafe_allow_html=True)
    st.markdown("")
    a, b = st.columns(2)
    a.markdown("**Built with**\n\n- Basic Pitch (Spotify): finds the notes\n- librosa: spectrogram and tempo\n"
               "- pretty_midi: MIDI files and playback\n- Plotly: interactive charts\n- Streamlit: the web interface\n\n"
               "**Written for this project:** chord naming and smoothing, key finding, single-melody detection, "
               "the accuracy check, transposing, the live player and the report.")
    b.markdown("**Good to know**\n\n- Works best on clean piano or guitar.\n- Only major, minor and 7th chords.\n"
               "- The model sometimes adds overtones as extra notes.\n- Tempo is a rough estimate.\n"
               "- Results are an automatic estimate. Use **Check accuracy** to measure them.")

st.markdown("---")
st.caption("Notes are found by **Basic Pitch** (Spotify, open source). Everything else in this app is the project's own code.")
