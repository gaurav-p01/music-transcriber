"""Build a single-file HTML report of the transcription (open it in any browser, works offline)."""
import datetime
import html

import engine as E
import visuals as V


def _fig(fig, first):
    if fig is None:
        return ""
    return fig.to_html(full_html=False, include_plotlyjs=True if first else False,
                       config={"displaylogo": False, "responsive": True})


def build_report(name, notes, chords, duration, key, bpm, single_melody, insight_lines,
                 spectro=None, evaluation=None):
    """Return the report as an HTML string. `spectro` is (db, times, midi) or None."""
    names = E.chord_names(chords)
    figs = [("Piano roll", V.piano_roll(notes, [] if single_melody else chords, duration))]
    if spectro is not None:
        figs.append(("What the audio looks like, with the detected notes", V.spectrogram_view(*spectro, notes)))
    figs.append(("Which notes are used", V.pitch_class_wheel(notes)))
    figs.append(("Notes per octave", V.octave_chart(notes)))
    figs.append(("How busy the music is", V.activity_chart(notes, duration)))
    if not single_melody and names:
        figs.append(("Time spent on each chord", V.chord_share_chart(chords)))
        figs.append(("Which chord follows which", V.transition_heatmap(names)))

    def card(label, value):
        return f'<div class="stat"><div class="l">{html.escape(label)}</div><div class="v">{html.escape(str(value))}</div></div>'

    stats = "".join([
        card("Length", f"{duration:.1f} s"), card("Notes found", len(notes)),
        card("Key", key[0]), card("Tempo (rough)", f"{bpm:.0f} BPM" if bpm else "n/a"),
        card("Chord changes", "n/a" if single_melody else len(names)),
        card("Range", f"{E.name_of(min(n['midi'] for n in notes))} to {E.name_of(max(n['midi'] for n in notes))}"),
    ])
    chips = "".join(f'<span class="chip">{html.escape(c)}</span>' for c in names) or "<em>none (single melody)</em>"
    bullets = "".join(f"<li>{html.escape(line).replace('**', '')}</li>" for line in insight_lines)

    ev_html = ""
    if evaluation:
        rows = "".join(
            f'<tr class="{r["result"]}"><td>{html.escape(r["expected"])}</td><td>{html.escape(r["detected"])}</td>'
            f'<td>{r["result"]}</td></tr>' for r in evaluation["rows"])
        ev_html = (f'<h2>Accuracy check</h2><p>Compared with the chords you entered: '
                   f'<b>{evaluation["recall"]:.0%}</b> of the real chords found in order '
                   f'(precision {evaluation["precision"]:.0%}, F1 {evaluation["f1"]:.0%}).</p>'
                   f'<table><tr><th>Expected</th><th>Detected</th><th>Result</th></tr>{rows}</table>')

    body = "".join(f"<h2>{html.escape(t)}</h2>{_fig(f, i == 0)}" for i, (t, f) in enumerate(figs))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Transcription report: {html.escape(name)}</title>
<style>
 body {{ font-family: Inter, system-ui, "Segoe UI", sans-serif; color:#1b2433; max-width:1050px; margin:0 auto; padding:28px 22px 60px; }}
 header {{ background:linear-gradient(135deg,#2f6fed,#7ea2ff); color:#fff; border-radius:18px; padding:26px 30px; margin-bottom:22px; }}
 header h1 {{ margin:0 0 4px; font-size:28px; }} header p {{ margin:0; opacity:.9; }}
 .stats {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin-bottom:10px; }}
 .stat {{ border:1px solid #e4e9f2; border-radius:12px; padding:12px 14px; }} .stat .l {{ color:#6b778c; font-size:12px; }}
 .stat .v {{ font-size:20px; font-weight:700; margin-top:2px; }}
 h2 {{ margin:30px 0 8px; font-size:19px; }}
 .chip {{ display:inline-block; padding:5px 12px; margin:3px 4px 3px 0; border-radius:999px; background:#dbe6fd; color:#12306b; font-weight:600; }}
 table {{ border-collapse:collapse; width:100%; max-width:560px; }} td,th {{ border:1px solid #e4e9f2; padding:6px 10px; text-align:left; }}
 tr.correct td {{ background:#eaf7ee; }} tr.wrong td,tr.missed td {{ background:#fdeceb; }} tr.extra td {{ background:#fff5e0; }}
 footer {{ margin-top:40px; color:#6b778c; font-size:13px; border-top:1px solid #e4e9f2; padding-top:14px; }}
</style></head><body>
<header><h1>Transcription report</h1><p>{html.escape(name)} &middot; generated {datetime.date.today():%d %B %Y}</p></header>
<div class="stats">{stats}</div>
<h2>Chord progression</h2><div>{chips}</div>
<h2>Highlights</h2><ul>{bullets}</ul>
{ev_html}
{body}
<footer>Notes were found with Basic Pitch (Spotify, open source). Chord naming, key estimate and charts were produced by
this project's own code. Results are an automatic estimate and can contain mistakes.</footer>
</body></html>"""
