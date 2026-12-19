"""Interactive Plotly charts. One blue hue is used for magnitude everywhere; orange marks
'what is playing / the detected notes' so the two ideas never share a colour."""
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

import engine as E

BLUE = "#2f6fed"
BLUE_DARK = "#16327a"
BLUE_LIGHT = "#dbe6fd"
ORANGE = "#ff8a3d"
GRID = "rgba(120,130,150,0.18)"
INK = "#1b2433"
SOFT = "#6b778c"
RAMP = [[0, "#bcd0f7"], [0.5, "#4f82ee"], [1, "#16327a"]]       # one hue, light -> dark
SPECTRO = [[0, "#f6f9ff"], [0.25, "#cfdcf8"], [0.55, "#6f97ee"], [0.8, "#2a58c4"], [1, "#0e2a66"]]


def _base(fig, height, **kw):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=kw.pop("t", 10), b=10),
                      template="plotly_white", paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", font=dict(color=INK, size=13),
                      hoverlabel=dict(font_size=13), **kw)
    return fig


def _note_axis(fig, lo, hi, row=None, col=None):
    ticks = [m for m in range(lo, hi + 1) if m % 12 == 0 or (hi - lo) <= 14]
    fig.update_yaxes(tickmode="array", tickvals=ticks, ticktext=[E.name_of(m) for m in ticks],
                     range=[lo - 0.5, hi + 0.5], gridcolor=GRID, row=row, col=col)


def _black_key_bands(fig, lo, hi, row=None, col=None):
    for m in range(lo, hi + 1):
        if m % 12 in (1, 3, 6, 8, 10):
            fig.add_hrect(y0=m - 0.5, y1=m + 0.5, fillcolor="rgba(120,130,150,0.10)", line_width=0,
                          layer="below", row=row, col=col)


def _chord_strip(fig, chords, row, col=1):
    fig.add_trace(go.Bar(
        x=[c["end"] - c["start"] - 0.04 for c in chords], base=[c["start"] + 0.02 for c in chords],
        y=[0.5] * len(chords), orientation="h", width=0.86,
        marker=dict(color=[BLUE_LIGHT if c["label"] != "N" else "rgba(150,160,175,0.18)" for c in chords]),
        text=["" if c["label"] == "N" else c["label"] for c in chords],
        textposition="inside", insidetextanchor="middle", textfont=dict(color=BLUE_DARK, size=14),
        hoverinfo="skip", showlegend=False), row=row, col=col)
    fig.update_yaxes(visible=False, range=[0, 1], row=row, col=col)


# ---------------------------------------------------------------- piano roll
def piano_roll(notes, chords, duration, color_by="Confidence", show_names=True, show_chords=True):
    rows = 2 if show_chords and chords else 1
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, vertical_spacing=0.04,
                        row_heights=[0.84, 0.16] if rows == 2 else [1.0])
    lo, hi = min(n["midi"] for n in notes) - 2, max(n["midi"] for n in notes) + 2
    _black_key_bands(fig, lo, hi, 1, 1)

    if color_by == "Octave":
        vals = [n["midi"] // 12 - 1 for n in notes]
        cmin, cmax, cbar = min(vals), max(vals) + 1e-9, "Octave"
    else:
        vals, cmin, cmax, cbar = [n["velocity"] for n in notes], 0, 1, "Confidence"

    names = [E.name_of(n["midi"]) if (show_names and n["end"] - n["start"] > 0.3) else "" for n in notes]
    fig.add_trace(go.Bar(
        x=[n["end"] - n["start"] for n in notes], base=[n["start"] for n in notes],
        y=[n["midi"] for n in notes], orientation="h", width=0.8,
        marker=dict(color=vals, colorscale=RAMP, cmin=cmin, cmax=cmax, line=dict(width=0),
                    colorbar=dict(title=cbar, thickness=10, len=0.55, y=0.72, tickfont=dict(size=11))),
        text=names, textposition="inside", insidetextanchor="start",
        textfont=dict(color="white", size=11),
        customdata=[[E.name_of(n["midi"]), n["start"], n["end"], n["velocity"]] for n in notes],
        hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]:.2f}s to %{customdata[2]:.2f}s"
                      "<br>confidence %{customdata[3]:.0%}<extra></extra>", showlegend=False), row=1, col=1)
    _note_axis(fig, lo, hi, 1, 1)
    if rows == 2:
        _chord_strip(fig, chords, 2)
    fig.update_xaxes(range=[0, duration], title_text="Time (seconds)", row=rows, col=1, gridcolor=GRID)
    return _base(fig, 560 if rows == 2 else 450, bargap=0)


# --------------------------------------------------------------- spectrogram
def spectrogram_view(db, times, midi, notes, show_notes=True):
    """What the audio looks like in musical pitches, with the detected notes drawn on top."""
    fig = go.Figure(go.Heatmap(z=db, x=times, y=midi, colorscale=SPECTRO, zmin=-70, zmax=0,
                               colorbar=dict(title="Loudness (dB)", thickness=10, len=0.6),
                               hovertemplate="%{x:.2f}s<br>pitch %{y:.1f}<br>%{z:.0f} dB<extra></extra>"))
    if show_notes:
        xs, ys = [], []
        for n in notes:
            if midi[0] <= n["midi"] <= midi[-1]:
                xs += [n["start"], n["end"], None]
                ys += [n["midi"], n["midi"], None]
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=ORANGE, width=4),
                                 name="Detected notes", hoverinfo="skip"))
    _note_axis(fig, int(np.floor(midi[0])), int(np.ceil(midi[-1])))
    fig.update_xaxes(title_text="Time (seconds)", range=[times[0], times[-1]])
    fig.update_layout(legend=dict(orientation="h", y=1.07, x=0))
    return _base(fig, 500, t=30)


# ------------------------------------------------------------------ insights
def pitch_class_wheel(notes):
    prof = E.pitch_class_profile(notes)
    share = prof / prof.sum() if prof.sum() else prof
    fig = go.Figure(go.Barpolar(
        r=share * 100, theta=E.NOTE_NAMES, marker=dict(color=share, colorscale=RAMP, line=dict(width=0)),
        hovertemplate="<b>%{theta}</b><br>%{r:.1f}% of the music<extra></extra>"))
    fig.update_layout(polar=dict(radialaxis=dict(showticklabels=False, gridcolor=GRID),
                                 angularaxis=dict(direction="clockwise", rotation=90, gridcolor=GRID)),
                      title=dict(text="Which notes are used", font=dict(size=15), x=0.02))
    return _base(fig, 340, t=50)


def octave_chart(notes):
    h = E.octave_histogram(notes)
    fig = go.Figure(go.Bar(x=[f"Octave {o}" for o in h], y=list(h.values()), marker_color=BLUE,
                           hovertemplate="%{x}: %{y} notes<extra></extra>"))
    fig.update_layout(title=dict(text="Notes per octave", font=dict(size=15), x=0.02))
    fig.update_yaxes(gridcolor=GRID)
    return _base(fig, 340, t=50)


def activity_chart(notes, duration):
    t, c = E.note_density(notes, duration)
    fig = go.Figure(go.Scatter(x=t, y=c, mode="lines", fill="tozeroy", line=dict(color=BLUE, width=2, shape="spline"),
                               fillcolor="rgba(47,111,237,0.18)",
                               hovertemplate="%{x:.0f}s: %{y} notes started<extra></extra>"))
    fig.update_layout(title=dict(text="How busy the music is (notes started per second)", font=dict(size=15), x=0.02))
    fig.update_xaxes(title_text="Time (seconds)", gridcolor=GRID)
    fig.update_yaxes(gridcolor=GRID, rangemode="tozero")
    return _base(fig, 300, t=50)


def confidence_chart(notes):
    fig = go.Figure(go.Histogram(x=[n["velocity"] * 100 for n in notes], nbinsx=20, marker_color=BLUE,
                                 hovertemplate="%{x:.0f}% confident: %{y} notes<extra></extra>"))
    fig.update_layout(title=dict(text="How sure the model is about each note", font=dict(size=15), x=0.02))
    fig.update_xaxes(title_text="Confidence (%)", gridcolor=GRID)
    fig.update_yaxes(title_text="Notes", gridcolor=GRID)
    return _base(fig, 300, t=50)


# -------------------------------------------------------------------- chords
def chord_share_chart(chords):
    share = E.chord_time_share(chords)
    if not share:
        return None
    labels, vals = list(share), list(share.values())
    fig = go.Figure(go.Bar(x=vals, y=labels, orientation="h", marker_color=BLUE,
                           text=[f"{v:.1f}s" for v in vals], textposition="outside",
                           hovertemplate="<b>%{y}</b>: %{x:.1f} s<extra></extra>"))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(title_text="Time spent on the chord (seconds)", gridcolor=GRID)
    fig.update_layout(title=dict(text="Time spent on each chord", font=dict(size=15), x=0.02))
    return _base(fig, max(240, 60 + 38 * len(labels)), t=50)


def transition_heatmap(labels):
    if len(set(labels)) < 2:
        return None
    uniq, m = E.chord_transitions(labels)
    fig = go.Figure(go.Heatmap(z=m, x=uniq, y=uniq, colorscale=[[0, "#f6f9ff"], [1, BLUE_DARK]],
                               xgap=3, ygap=3, showscale=False,
                               text=[[str(v) if v else "" for v in row] for row in m], texttemplate="%{text}",
                               hovertemplate="%{y} then %{x}: %{z} times<extra></extra>"))
    fig.update_yaxes(autorange="reversed", title_text="From")
    fig.update_xaxes(title_text="To", side="top")
    fig.update_layout(title=dict(text="Which chord follows which", font=dict(size=15), x=0.02, y=0.98))
    return _base(fig, 420, t=80)
