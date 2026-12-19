"""Live player: scrolling piano roll + on-screen keyboard that light up while the audio plays.

This is a self-contained HTML/JavaScript component. It shows the notes found by the model moving past a
playhead, the chord that is playing, and a keyboard whose keys light up. You can switch between the
original recording and the transcription played back, to hear how close they are.
"""
import base64
import json

TEMPLATE = r"""
<style>
  :root { color-scheme: light; --ink:#1b2433; --soft:#6b778c; --blue:#2f6fed; --blue-dark:#16327a;
          --light:#dbe6fd; --orange:#ff8a3d; --line:#e4e9f2; }
  * { box-sizing: border-box; }
  body { margin:0; font-family: Inter, system-ui, -apple-system, "Segoe UI", sans-serif; color:var(--ink); background:transparent; }
  .card { border:1px solid var(--line); border-radius:16px; padding:16px 18px 14px; background:#fff;
          box-shadow:0 2px 14px rgba(30,60,120,0.07); }
  .top { display:flex; align-items:center; gap:14px; flex-wrap:wrap; margin-bottom:10px; }
  #chord { font-size:46px; font-weight:800; letter-spacing:-0.02em; min-width:130px; line-height:1; color:var(--blue-dark); }
  .meta { display:flex; flex-direction:column; gap:3px; min-width:150px; }
  #next { color:var(--soft); font-size:14px; }
  #playing { font-size:14px; font-weight:600; color:var(--orange); min-height:19px; }
  .sp { flex:1; }
  .seg { display:inline-flex; border:1px solid var(--line); border-radius:999px; overflow:hidden; }
  .seg button { border:0; background:#fff; padding:7px 14px; font-size:13px; font-weight:600; color:var(--soft); cursor:pointer; }
  .seg button.on { background:var(--blue); color:#fff; }
  select { border:1px solid var(--line); border-radius:999px; padding:7px 10px; font-size:13px; color:var(--ink); background:#fff; }
  canvas { width:100%; display:block; border-radius:10px; }
  #roll { background:#fbfcff; cursor:pointer; border:1px solid var(--line); }
  #keys { margin-top:6px; }
  .controls { display:flex; align-items:center; gap:12px; margin-top:12px; }
  #play { width:42px; height:42px; border-radius:50%; border:0; background:var(--blue); color:#fff; font-size:16px; cursor:pointer;
          display:flex; align-items:center; justify-content:center; box-shadow:0 3px 10px rgba(47,111,237,.35); }
  #play:hover { background:#2559c7; }
  #seek { flex:1; accent-color:var(--blue); }
  #time { font-variant-numeric:tabular-nums; color:var(--soft); font-size:13px; min-width:92px; text-align:right; }
  .legend { display:flex; gap:16px; margin-top:8px; color:var(--soft); font-size:12px; flex-wrap:wrap; }
  .dot { display:inline-block; width:10px; height:10px; border-radius:3px; margin-right:5px; vertical-align:-1px; }
</style>
<div class="card" id="card">
  <div class="top">
    <div id="chord">-</div>
    <div class="meta"><div id="playing"></div><div id="next"></div></div>
    <div class="sp"></div>
    <div class="seg" id="modeSeg">
      <button id="bOrig" class="on">Original</button><button id="bSyn">Transcribed</button>
    </div>
    <select id="span" title="How much time is visible">
      <option value="10">10 s view</option><option value="20" selected>20 s view</option>
      <option value="40">40 s view</option><option value="0">Whole song</option>
    </select>
  </div>
  <canvas id="roll" style="height:300px"></canvas>
  <canvas id="keys" style="height:84px"></canvas>
  <div class="controls">
    <button id="play" title="Play / pause (space)">&#9654;</button>
    <input id="seek" type="range" min="0" max="1000" value="0">
    <div id="time">0:00 / 0:00</div>
  </div>
  <div class="legend">
    <span><span class="dot" style="background:#9db8f5"></span>notes coming up</span>
    <span><span class="dot" style="background:var(--orange)"></span>playing now</span>
    <span><span class="dot" style="background:#cdd8ee"></span>already played</span>
    <span>Click or drag the piano roll to jump. Space = play / pause.</span>
  </div>
  <audio id="au" preload="auto"></audio>
</div>
<script>
const D = /*DATA*/;
const $ = id => document.getElementById(id);
const au = $('au'), roll = $('roll'), keys = $('keys'), rctx = roll.getContext('2d'), kctx = keys.getContext('2d');
let mode = 'orig', span = 20, hover = null, dirty = true, dragging = false, W = 0, dpr = 1;
au.src = D.src.orig;
if (!D.src.syn) { $('bSyn').style.display = 'none'; }
const NAMES = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B'];
const noteName = m => NAMES[m % 12] + (Math.floor(m / 12) - 1);
const isBlack = m => [1,3,6,8,10].includes(m % 12);
const fmt = t => { t = Math.max(0, t); return Math.floor(t/60) + ':' + String(Math.floor(t%60)).padStart(2,'0'); };
const dur = () => (isFinite(au.duration) && au.duration > 0) ? Math.max(au.duration, D.dur * 0.5) : D.dur;

function resize() {
  dpr = window.devicePixelRatio || 1;
  W = roll.clientWidth;
  for (const [c, h] of [[roll, 300], [keys, 84]]) {
    c.width = Math.round(W * dpr); c.height = Math.round(h * dpr);
    c.getContext('2d').setTransform(dpr, 0, 0, dpr, 0, 0);
  }
  dirty = true;
}
window.addEventListener('resize', resize);
new ResizeObserver(resize).observe($('card'));

function view(t) {
  if (span === 0) return [0, D.dur];
  const v0 = Math.min(Math.max(t - span * 0.3, 0), Math.max(D.dur - span, 0));
  return [v0, v0 + span];
}

function rrect(c, x, y, w, h, r) {
  c.beginPath();
  if (!(w > 0.5 && h > 0.5)) { c.rect(x, y, Math.max(w, 0), Math.max(h, 0)); return; }   // too small to round
  r = Math.max(0, Math.min(r, w / 2, h / 2));
  c.moveTo(x + r, y); c.arcTo(x + w, y, x + w, y + h, r); c.arcTo(x + w, y + h, x, y + h, r);
  c.arcTo(x, y + h, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath();
}

function drawRoll(t) {
  const H = 300, L = 40, R = 8, T = 6, B = D.chords.length ? 34 : 8, ph = H - T - B, pw = W - L - R;
  const [v0, v1] = view(t), n = D.hi - D.lo + 1, rowH = ph / n;
  const xOf = s => L + (s - v0) / (v1 - v0) * pw, yOf = m => T + (D.hi - m) * rowH;
  const c = rctx; c.clearRect(0, 0, W, H);
  for (let m = D.lo; m <= D.hi; m++) {           // key bands
    if (isBlack(m)) { c.fillStyle = 'rgba(120,130,150,0.09)'; c.fillRect(L, yOf(m), pw, rowH); }
    if (m % 12 === 0) { c.strokeStyle = 'rgba(120,130,150,0.28)'; c.lineWidth = 1; c.beginPath();
      c.moveTo(L, yOf(m) + rowH); c.lineTo(L + pw, yOf(m) + rowH); c.stroke();
      c.fillStyle = '#6b778c'; c.font = '11px system-ui'; c.textAlign = 'right'; c.textBaseline = 'middle';
      c.fillText(noteName(m), L - 6, yOf(m) + rowH / 2); }
  }
  const step = (v1 - v0) > 60 ? 10 : (v1 - v0) > 25 ? 5 : 2;     // time grid
  c.textAlign = 'center'; c.textBaseline = 'top';
  for (let s = Math.ceil(v0 / step) * step; s <= v1; s += step) {
    const x = xOf(s); c.strokeStyle = 'rgba(120,130,150,0.18)'; c.beginPath(); c.moveTo(x, T); c.lineTo(x, T + ph); c.stroke();
  }
  c.save(); c.beginPath(); c.rect(L, 0, pw, H); c.clip();
  for (const nt of D.notes) {                     // notes
    const [s, e, m, v] = nt; if (e < v0 || s > v1) continue;
    const x = xOf(s), w = Math.max(xOf(e) - x, 2), y = yOf(m) + 1, h = Math.max(rowH - 2, 2);
    const active = s <= t && t < e, past = e <= t;
    c.fillStyle = active ? '#ff8a3d' : past ? '#cdd8ee' : `rgba(47,111,237,${0.45 + 0.55 * v})`;
    rrect(c, x, y, w, h, 3); c.fill();
    if (active) { c.strokeStyle = 'rgba(255,138,61,0.55)'; c.lineWidth = 3; rrect(c, x - 1, y - 1, w + 2, h + 2, 4); c.stroke(); }
    if (hover === nt) { c.strokeStyle = '#16327a'; c.lineWidth = 2; rrect(c, x, y, w, h, 3); c.stroke(); }
  }
  if (D.chords.length) {                          // chord strip
    const y = T + ph + 6, h = B - 10;
    for (const ch of D.chords) {
      if (ch.e < v0 || ch.s > v1) continue;
      const x = xOf(ch.s) + 1, w = xOf(ch.e) - xOf(ch.s) - 2, on = ch.s <= t && t < ch.e;
      c.fillStyle = ch.l === 'N' ? 'rgba(150,160,175,0.15)' : on ? '#2f6fed' : '#dbe6fd';
      rrect(c, x, y, Math.max(w, 1), h, 5); c.fill();
      if (ch.l !== 'N' && w > 22) { c.fillStyle = on ? '#fff' : '#16327a'; c.font = '600 13px system-ui';
        c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(ch.l, x + w / 2, y + h / 2 + 1); }
    }
  }
  c.restore();
  const px = xOf(t);                              // playhead
  c.strokeStyle = '#1b2433'; c.lineWidth = 2; c.beginPath(); c.moveTo(px, T); c.lineTo(px, T + ph + (B > 8 ? 30 : 0)); c.stroke();
  c.fillStyle = '#1b2433'; c.beginPath(); c.moveTo(px - 6, T); c.lineTo(px + 6, T); c.lineTo(px, T + 9); c.fill();
  if (hover) {                                    // tooltip
    const tip = noteName(hover[2]) + '  ' + hover[0].toFixed(2) + 's - ' + hover[1].toFixed(2) + 's  (' + Math.round(hover[3] * 100) + '%)';
    c.font = '12px system-ui'; const tw = c.measureText(tip).width + 14;
    let tx = Math.min(xOf(hover[0]), W - tw - 4), ty = Math.max(yOf(hover[2]) - 28, 2);
    c.fillStyle = 'rgba(27,36,51,0.92)'; rrect(c, tx, ty, tw, 22, 6); c.fill();
    c.fillStyle = '#fff'; c.textAlign = 'left'; c.textBaseline = 'middle'; c.fillText(tip, tx + 7, ty + 11);
  }
}

function drawKeys(t) {
  const H = 84, c = kctx; c.clearRect(0, 0, W, H);
  const whites = []; for (let m = D.lo; m <= D.hi; m++) if (!isBlack(m)) whites.push(m);
  const kw = W / whites.length, active = new Set();
  for (const nt of D.notes) if (nt[0] <= t && t < nt[1]) active.add(nt[2]);
  const xOfW = new Map(); whites.forEach((m, i) => xOfW.set(m, i * kw));
  whites.forEach((m, i) => {
    c.fillStyle = active.has(m) ? '#ff8a3d' : '#ffffff'; c.strokeStyle = '#c9d2e3'; c.lineWidth = 1;
    rrect(c, i * kw + 0.5, 0.5, kw - 1, H - 1, 4); c.fill(); c.stroke();
    if (m % 12 === 0) { c.fillStyle = active.has(m) ? '#fff' : '#8a96ab'; c.font = '10px system-ui'; c.textAlign = 'center';
      c.textBaseline = 'alphabetic'; c.fillText(noteName(m), i * kw + kw / 2, H - 6); }
  });
  for (let m = D.lo; m <= D.hi; m++) if (isBlack(m) && xOfW.has(m - 1)) {
    c.fillStyle = active.has(m) ? '#ff8a3d' : '#1b2433'; rrect(c, xOfW.get(m - 1) + kw * 0.66, 0, kw * 0.62, H * 0.6, 3); c.fill();
  }
}

function updateText(t) {
  const act = D.notes.filter(n => n[0] <= t && t < n[1]).map(n => n[2]).sort((a, b) => a - b);
  $('playing').textContent = act.length ? 'Playing: ' + [...new Set(act.map(noteName))].slice(0, 8).join('  ') : '';
  if (D.chords.length) {
    const i = D.chords.findIndex(c => c.s <= t && t < c.e);
    $('chord').textContent = (i >= 0 && D.chords[i].l !== 'N') ? D.chords[i].l : '-';
    const nx = i >= 0 ? D.chords.slice(i + 1).find(c => c.l !== 'N') : D.chords.find(c => c.s > t && c.l !== 'N');
    $('next').textContent = nx ? 'next: ' + nx.l : '';
  } else { $('chord').textContent = act.length ? '♪' : '-'; $('next').textContent = D.melody ? 'single melody' : ''; }
  $('time').textContent = fmt(t) + ' / ' + fmt(dur());
  if (!dragging) $('seek').value = Math.round(1000 * t / dur());
}

let lastT = -1, lastDraw = 0;
function frame() {
  requestAnimationFrame(frame);                  // schedule first so one bad frame can never stop the loop
  const t = au.currentTime;
  if (dirty || !au.paused || t !== lastT) {
    try { drawRoll(t); drawKeys(t); updateText(t); } catch (err) { console.error(err); }
    lastT = t; dirty = false;
  }
}

function seekToX(ev) {
  const r = roll.getBoundingClientRect(), L = 40, R = 8, [v0, v1] = view(au.currentTime);
  const t = v0 + ((ev.clientX - r.left) - L) / (W - L - R) * (v1 - v0);
  au.currentTime = Math.min(Math.max(t, 0), dur() - 0.01); dirty = true;
}
roll.addEventListener('mousedown', e => { dragging = true; seekToX(e); });
window.addEventListener('mouseup', () => { dragging = false; });
roll.addEventListener('mousemove', e => {
  if (dragging) seekToX(e);
  const r = roll.getBoundingClientRect(), L = 40, R = 8, T = 6, B = D.chords.length ? 34 : 8;
  const [v0, v1] = view(au.currentTime), x = e.clientX - r.left, y = e.clientY - r.top;
  const t = v0 + (x - L) / (W - L - R) * (v1 - v0), n = D.hi - D.lo + 1, rowH = (300 - T - B) / n;
  const m = D.hi - Math.floor((y - T) / rowH);
  const hit = D.notes.find(nt => nt[2] === m && nt[0] <= t && t <= nt[1]) || null;
  if (hit !== hover) { hover = hit; dirty = true; }
});
roll.addEventListener('mouseleave', () => { hover = null; dirty = true; });

function toggle() { au.paused ? au.play() : au.pause(); }
$('play').addEventListener('click', toggle);
au.addEventListener('play', () => { $('play').innerHTML = '&#10073;&#10073;'; });
au.addEventListener('pause', () => { $('play').innerHTML = '&#9654;'; dirty = true; });
au.addEventListener('ended', () => { $('play').innerHTML = '&#9654;'; dirty = true; });
au.addEventListener('loadedmetadata', () => { dirty = true; });
$('seek').addEventListener('input', e => { au.currentTime = dur() * e.target.value / 1000; dirty = true; });
$('seek').addEventListener('mousedown', () => { dragging = true; });
$('seek').addEventListener('mouseup', () => { dragging = false; });
document.addEventListener('keydown', e => {
  if (e.code === 'Space') { e.preventDefault(); toggle(); }
  if (e.code === 'ArrowRight') { au.currentTime = Math.min(au.currentTime + 5, dur()); dirty = true; }
  if (e.code === 'ArrowLeft') { au.currentTime = Math.max(au.currentTime - 5, 0); dirty = true; }
});
$('span').addEventListener('change', e => { span = parseFloat(e.target.value); dirty = true; });
function setMode(m) {
  if (m === mode || !D.src[m]) return;
  const t = au.currentTime, was = !au.paused; mode = m; au.src = D.src[m];
  au.addEventListener('loadedmetadata', () => { au.currentTime = Math.min(t, dur()); if (was) au.play(); }, { once: true });
  au.load(); $('bOrig').classList.toggle('on', m === 'orig'); $('bSyn').classList.toggle('on', m === 'syn');
}
$('bOrig').addEventListener('click', () => setMode('orig'));
$('bSyn').addEventListener('click', () => setMode('syn'));
resize(); requestAnimationFrame(frame);
</script>
"""


def _data_uri(raw: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def player_html(notes, chords, duration, orig_bytes, orig_mime, syn_bytes=None, melody=False):
    """Build the player page. `chords` may be empty (single melody)."""
    lo = (min(n["midi"] for n in notes) - 1) // 12 * 12            # start the keyboard on a C
    hi = (max(n["midi"] for n in notes) + 1) // 12 * 12 + 11       # end it on a B
    if hi - lo + 1 > 84:                                           # at most 7 octaves: keep the busiest 7
        best = max(range(lo, hi - 83, 12),
                   key=lambda start: sum(start <= n["midi"] <= start + 83 for n in notes))
        lo, hi = best, best + 83
    data = {
        "notes": [[round(n["start"], 3), round(n["end"], 3), n["midi"], round(n["velocity"], 2)] for n in notes],
        "chords": [{"s": round(c["start"], 3), "e": round(c["end"], 3), "l": c["label"]} for c in chords],
        "dur": round(duration, 3), "lo": lo, "hi": hi, "melody": melody,
        "src": {"orig": _data_uri(orig_bytes, orig_mime),
                "syn": _data_uri(syn_bytes, "audio/wav") if syn_bytes else None},
    }
    return TEMPLATE.replace("/*DATA*/", json.dumps(data))
