"""Build the per-instrument QC flow diagrams in docs/assets/qc-flow/.

Each reader's QC rules are evaluated together (``QCFlagBuilder``), not one after
another: every rule writes its name into ``QC_Flag``, and any *error* rule sets
``QC_Invalid``, which blanks the row in the public output. The diagrams draw
exactly that — rule groups feeding one flag combiner, then the error decision.

The rule text here summarises the "QC rules" table of each instrument page
(``docs/api/instruments/<family>/<INST>.md``), which stays the single source of
truth. Change a rule there and here together.

Design follows the diagram-design skill (editorial flowchart, default palette).

    python scripts/build_qc_flow.py            # write HTML + PNG for all
    python scripts/build_qc_flow.py --no-png   # HTML only

PNG needs Google Chrome; it screenshots a bare copy of the SVG at 2x.
"""
from __future__ import annotations

import argparse
import html
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs' / 'assets' / 'qc-flow'
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'

# Each group: (tag, title, rule names, threshold summary, advisory?)
# Advisory rules are recorded in QC_Flag but never blank a row.
ERR, ADV = False, True
INSTRUMENTS = {
    'AE33': ('Magee AE33 aethalometer', 'AE33 .dat · 1 min', [
        ('STATUS', 'Instrument status', 'Status Error', 'non-whitelisted Status code', ERR),
        ('STATUS', 'Filter tape', 'Tape Error', 'Status tape field = 384 (tape not moving / end)', ADV),
        ('RANGE', 'BC range', 'Invalid BC', 'any BC1–BC7 ≤ 0 or > 20 000 ng/m³', ERR),
        ('DERIVED', 'AAE, after _process', 'Invalid AAE', 'AAE < 0.7 or > 3.0', ERR),
        ('ADVISORY', 'Hourly completeness', 'Insufficient', '< 50 % of the points an hour can hold', ADV),
    ]),
    'BC1054': ('Met One BC1054 aethalometer', 'BC1054 .csv · 1 min', [
        ('STATUS', 'Instrument status', 'Status Error', 'non-whitelisted Status code', ERR),
        ('RANGE', 'BC range', 'Invalid BC', 'any BC1–BC10 ≤ 0 or > 20 000 ng/m³', ERR),
        ('DERIVED', 'AAE, after _process', 'Invalid AAE', 'AAE < 0.7 or > 3.0', ERR),
        ('ADVISORY', 'Hourly completeness', 'Insufficient', '< 50 % of the points an hour can hold', ADV),
    ]),
    'MA350': ('AethLabs MA350 aethalometer', 'MA350 .csv · 1 min', [
        ('STATUS', 'Instrument status', 'Status Error', 'non-whitelisted Status code', ERR),
        ('RANGE', 'BC range', 'Invalid BC', 'any BC1–BC5 ≤ 0 or > 20 000 ng/m³', ERR),
        ('DERIVED', 'AAE, after _process', 'Invalid AAE', 'AAE < 0.7 or > 3.0', ERR),
        ('ADVISORY', 'Hourly completeness', 'Insufficient', '< 50 % of the points an hour can hold', ADV),
    ]),
    'Aurora': ('Ecotech Aurora nephelometer', 'Aurora .csv · 1 min', [
        ('STATUS', 'Instrument status', 'Status Error', 'Status ≠ 0', ERR),
        ('RANGE', 'Scattering range', 'No Data · Invalid Scat Value', 'all NaN, or any ≤ 0 or > 2 000 Mm⁻¹', ERR),
        ('PHYSICS', 'Wavelength order', 'Invalid Scat Rel', 'B < G and G < R (inverted)', ERR),
        ('ADVISORY', 'Hourly completeness', 'Insufficient', '< 50 % of the points an hour can hold', ADV),
    ]),
    'SMPS': ('TSI SMPS', 'AIM export · per scan', [
        ('STATUS', 'Instrument status', 'Status Error', 'non-whitelisted token, six status columns', ERR),
        ('RANGE', 'Total number', 'Invalid Number Conc', 'total < 10 or > 1e6 #/cm³, or NaN', ERR),
        ('SCAN', 'Scan integrity', 'Truncated Scan · CPC Over-range · DMA Water Ingress', 'ramp cut · bin > CPC ceiling · ≥ 400 nm > 4 000', ERR),
        ('ADVISORY', 'Hourly completeness', 'Insufficient', '< 50 % of the scans an hour can hold', ADV),
    ]),
    'APS': ('TSI APS 3321', 'APS export · per scan', [
        ('STATUS', 'Instrument status', 'Status Error', 'non-whitelisted bit in Status Flags', ERR),
        ('RANGE', 'Total number', 'Invalid Number Conc', 'total < 1 or > 700 #/cm³, or NaN', ERR),
        ('EVENT', 'Time of flight', 'Event 4 High', 'Event 4 > 100 per scan', ERR),
        ('ADVISORY', 'Hourly completeness', 'Insufficient', '< 50 % of the scans an hour can hold', ADV),
    ]),
    'TEOM': ('Thermo TEOM 1405', 'TEOM export · 6 min', [
        ('STATUS', 'Instrument status', 'Status Error · High Noise', 'non-whitelisted status bit · noise ≥ 0.01', ERR),
        ('PHYSICS', 'Mass consistency', 'Non-positive · NV > Total', 'PM ≤ 0, or PM_NV > PM_Total', ERR),
        ('SPIKE', 'Sudden change', 'Spike', 'PM change > 3 × median change', ERR),
        ('ADVISORY', 'Hourly completeness', 'Insufficient', '< 50 % of the points an hour can hold', ADV),
    ]),
    'Xact': ('Cooper Xact 625i', 'Xact export · 1 h', [
        ('STATUS', 'Instrument mode', 'Calibration Mode · Instrument Error', 'SAMPLE_TYPE ≠ 1 · ALARM 100–110', ERR),
        ('RANGE', 'Element range', 'Invalid Value', 'any element < 0 or > 100 000 ng/m³', ERR),
        ('STANDARD', 'Internal standard', 'Internal Std Drift', 'Nb outside ±20 % of its median', ERR),
        ('ADVISORY', 'Warnings', 'Upscale Warning · High Uncertainty', 'ALARM 200–203 · value ≥ MDL but < 3σ', ADV),
    ]),
    'OCEC': ('Sunset OCEC analyzer', 'Sunset LCRes · 1 h', [
        ('RANGE', 'Carbon range', 'Invalid Carbon · Missing OC', '≤ −5 or > 100 µgC/m³ · OC is NaN', ERR),
        ('SPIKE', 'Sudden change', 'Spike', 'OC/EC change > 3 × median change', ERR),
        ('ADVISORY', 'Detection limit', 'Below MDL', 'OC ≤ 0.3, EC ≤ 0.015 µgC/m³', ADV),
    ]),
    'IGAC': ('IGAC ion chromatograph', 'IGAC export · 1 h', [
        ('MISSING', 'Main ions', 'Missing Main', 'NH₄⁺, SO₄²⁻ or NO₃⁻ is NaN', ERR),
        ('RANGE', 'Measurement range', 'Above MR', 'any species above its stated range', ERR),
        ('CLOSURE', 'Mass and ion balance', 'Mass Closure · Ion Balance', 'Σ ions > PM2.5 · C/A ratio outside 1.5 × IQR', ERR),
    ]),
}

SANS = "'Geist', system-ui, sans-serif"
MONO = "'Geist Mono', ui-monospace, monospace"
INK, MUTED, LABEL, ACCENT = '#2d3142', '#4f5d75', '#5a6580', '#bf4520'
PAPER = '#f5f5f5'
FONTS = ('https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1'
         '&family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500;600&display=swap')

W = 1280
GROUP_H, GROUP_GAP = 72, 24
TOP = 48
X_IN, W_IN = 40, 168
X_G, W_G = 256, 336
X_C, W_C = 640, 176
DX, DHW, DHH = 936, 72, 56           # diamond centre x, half width, half height
X_N, W_N = 1056, 184                 # masked-row node
END_W, END_H = 176, 56


def esc(s: str) -> str:
    return html.escape(s, quote=False)


class Svg:
    def __init__(self):
        self.parts: list[str] = []

    def add(self, s: str):
        self.parts.append(s)

    def text(self, x, y, s, size=12, fill=INK, weight=None, font=SANS, anchor='middle', ls=None):
        w = f' font-weight="{weight}"' if weight else ''
        l = f' letter-spacing="{ls}"' if ls else ''
        self.add(f'<text x="{x}" y="{y}" fill="{fill}" font-size="{size}"{w} font-family="{font}" '
                 f'text-anchor="{anchor}"{l}>{esc(s)}</text>')

    def tag(self, x, y, s, stroke, fill):
        w = 8 + 5 * len(s)
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="12" rx="2" fill="transparent" '
                 f'stroke="{stroke}" stroke-width="0.8"/>')
        self.text(x + w / 2, y + 9, s, size=7, fill=fill, font=MONO, ls='0.08em')

    def box(self, x, y, w, h, fill, stroke, dash=False, rx=6):
        d = ' stroke-dasharray="5,4"' if dash else ''
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{PAPER}"/>')
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="1"{d}/>')

    def label(self, cx, y, s, fill=LABEL):
        w = 7 * len(s) + 12
        self.add(f'<rect x="{cx - w / 2}" y="{y - 11}" width="{w}" height="14" rx="2" fill="{PAPER}"/>')
        self.text(cx, y, s, size=9, fill=fill, font=MONO, weight=500, ls='0.06em')


def build_svg(code: str, slug: str) -> tuple[str, int]:
    name, source, groups = INSTRUMENTS[code]
    n = len(groups)
    span = n * GROUP_H + (n - 1) * GROUP_GAP
    cy = TOP + span // 2
    end_y = cy + DHH + 56
    legend_y = max(TOP + span, end_y + END_H) + 48
    H = legend_y + 56

    s = Svg()
    s.add(f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" '
          f'aria-labelledby="{slug}-title {slug}-desc">')
    s.add(f'<title id="{slug}-title">{esc(code)} QC flow</title>')
    rules = '; '.join(g[2] for g in groups)
    s.add(f'<desc id="{slug}-desc">{esc(name)}: the reader evaluates every QC rule together '
          f'({esc(rules)}); error rules blank the row, advisory rules only flag it.</desc>')
    s.add(f'''<defs>
<marker id="{slug}-arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{MUTED}"/></marker>
<marker id="{slug}-arrow-accent" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto"><polygon points="0 0, 8 3, 0 6" fill="{ACCENT}"/></marker>
</defs>''')
    s.add(f'<rect width="100%" height="100%" fill="{PAPER}"/>')
    arrow, arrow_acc = f'url(#{slug}-arrow)', f'url(#{slug}-arrow-accent)'

    # ---- connectors first ----
    for i, g in enumerate(groups):
        gy = TOP + i * (GROUP_H + GROUP_GAP) + GROUP_H // 2
        s.add(f'<line x1="{X_IN + W_IN}" y1="{gy}" x2="{X_G - 8}" y2="{gy}" stroke="{MUTED}" '
              f'stroke-width="1.2" marker-end="{arrow}"/>')
        dash = ' stroke-dasharray="5,4"' if g[4] else ''
        s.add(f'<line x1="{X_G + W_G}" y1="{gy}" x2="{X_C - 8}" y2="{gy}" stroke="{MUTED}" '
              f'stroke-width="1.2"{dash} marker-end="{arrow}"/>')
    s.add(f'<line x1="{X_C + W_C}" y1="{cy}" x2="{DX - DHW - 8}" y2="{cy}" stroke="{MUTED}" '
          f'stroke-width="1.2" marker-end="{arrow}"/>')
    s.add(f'<line x1="{DX + DHW}" y1="{cy}" x2="{X_N - 8}" y2="{cy}" stroke="{ACCENT}" '
          f'stroke-width="1.4" marker-end="{arrow_acc}"/>')
    s.add(f'<line x1="{DX}" y1="{cy + DHH}" x2="{DX}" y2="{end_y - 8}" stroke="{MUTED}" '
          f'stroke-width="1.2" marker-end="{arrow}"/>')
    nx = X_N + W_N // 2
    ey = end_y + END_H // 2
    s.add(f'<path d="M {nx},{cy + 32} V {ey - 8} Q {nx},{ey} {nx - 8},{ey} H {DX + END_W // 2 + 8}" '
          f'fill="none" stroke="{MUTED}" stroke-width="1.2" marker-end="{arrow}"/>')

    # ---- arrow labels ----
    s.label((DX + DHW + X_N) // 2, cy - 12, 'YES', fill=ACCENT)
    s.add(f'<rect x="{DX + 12}" y="{cy + DHH + 14}" width="68" height="14" rx="2" fill="{PAPER}"/>')
    s.text(DX + 16, cy + DHH + 25, 'NO · KEEP', size=9, fill=LABEL, font=MONO, weight=500, anchor='start', ls='0.06em')
    s.add(f'<rect x="{nx + 12}" y="{ey - 40}" width="68" height="14" rx="2" fill="{PAPER}"/>')
    s.text(nx + 16, ey - 29, 'MASKED', size=9, fill=LABEL, font=MONO, weight=500, anchor='start', ls='0.06em')

    # ---- nodes ----
    # input
    s.box(X_IN, TOP, W_IN, span, 'rgba(79,93,117,0.10)', LABEL)
    s.tag(X_IN + 8, TOP + 8, 'INPUT', 'rgba(90,101,128,0.40)', LABEL)
    s.text(X_IN + W_IN / 2, cy - 8, 'Raw files', weight=600)
    s.text(X_IN + W_IN / 2, cy + 10, source, size=9, fill=MUTED, font=MONO)
    s.text(X_IN + W_IN / 2, cy + 24, 'parse · time grid', size=9, fill=MUTED, font=MONO)

    # rule groups
    for i, (tag, title, names, thr, adv) in enumerate(groups):
        y = TOP + i * (GROUP_H + GROUP_GAP)
        if adv:
            s.box(X_G, y, W_G, GROUP_H, 'rgba(45,49,66,0.02)', 'rgba(45,49,66,0.40)', dash=True)
            s.tag(X_G + 8, y + 8, tag, 'rgba(45,49,66,0.30)', LABEL)
        else:
            s.box(X_G, y, W_G, GROUP_H, '#ffffff', INK)
            s.tag(X_G + 8, y + 8, tag, 'rgba(45,49,66,0.40)', INK)
        s.text(X_G + W_G / 2, y + 30, title, weight=600)
        s.text(X_G + W_G / 2, y + 47, names, size=9, fill=INK, font=MONO, weight=500)
        s.text(X_G + W_G / 2, y + 61, thr, size=9, fill=MUTED, font=MONO)

    # combine flags
    s.box(X_C, TOP, W_C, span, 'rgba(45,49,66,0.05)', MUTED)
    s.tag(X_C + 8, TOP + 8, 'FLAGS', 'rgba(79,93,117,0.50)', MUTED)
    s.text(X_C + W_C / 2, cy - 26, 'Combine flags', weight=600)
    for k, line in enumerate(['QC_Flag: every rule', 'QC_Invalid: error rules', 'outlier.json → NaN']):
        s.text(X_C + W_C / 2, cy - 6 + k * 16, line, size=9, fill=MUTED, font=MONO)

    # decision diamond
    pts = f'{DX},{cy - DHH} {DX + DHW},{cy} {DX},{cy + DHH} {DX - DHW},{cy}'
    s.add(f'<polygon points="{pts}" fill="{PAPER}"/>')
    s.add(f'<polygon points="{pts}" fill="#ffffff" stroke="{INK}" stroke-width="1"/>')
    s.text(DX, cy - 3, 'Any error', weight=600)
    s.text(DX, cy + 13, 'rule fired?', weight=600)

    # masked row (focal)
    s.box(X_N, cy - 32, W_N, 64, 'rgba(191,69,32,0.08)', ACCENT)
    s.tag(X_N + 8, cy - 24, 'MASK', 'rgba(191,69,32,0.50)', ACCENT)
    s.text(nx, cy + 2, 'Row set to NaN', weight=600)
    s.text(nx, cy + 18, 'QC_Invalid = True', size=9, fill=MUTED, font=MONO)

    # end
    ex = DX - END_W // 2
    s.box(ex, end_y, END_W, END_H, '#ffffff', INK, rx=20)
    s.text(DX, ey - 2, 'Reader output', weight=600)
    s.text(DX, ey + 14, f'output_{code.lower()}.csv', size=9, fill=MUTED, font=MONO)

    # ---- legend ----
    s.add(f'<line x1="40" y1="{legend_y - 16}" x2="{W - 40}" y2="{legend_y - 16}" stroke="rgba(45,49,66,0.10)" stroke-width="0.8"/>')
    s.text(40, legend_y, 'LEGEND', size=8, fill=MUTED, font=MONO, anchor='start', ls='0.18em')
    ly = legend_y + 20
    items = [
        ('#ffffff', INK, False, 'Error rule — blanks the row'),
        ('rgba(45,49,66,0.02)', 'rgba(45,49,66,0.40)', True, 'Advisory rule — flag only, data kept'),
        ('rgba(191,69,32,0.08)', ACCENT, False, 'Masked in the output'),
    ]
    if not any(g[4] for g in groups):
        items = [it for it in items if not it[2]]
    lx = 40
    for fill, stroke, dash, txt in items:
        d = ' stroke-dasharray="3,2"' if dash else ''
        s.add(f'<rect x="{lx}" y="{ly - 9}" width="14" height="10" rx="2" fill="{fill}" stroke="{stroke}" stroke-width="1"{d}/>')
        s.text(lx + 20, ly, txt, size=12, fill=MUTED, weight=500, anchor='start')
        lx += 44 + int(7.2 * len(txt))
    s.add('</svg>')
    return '\n'.join(s.parts), H


PAGE = '''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{code} QC flow</title>
  <link href="{fonts}" rel="stylesheet">
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ font-family: 'Geist', system-ui, sans-serif; background: #f5f5f5; color: #2d3142;
           min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 3rem 2rem; }}
    .frame {{ max-width: 1360px; width: 100%; min-width: 0; }}
    .diagram-container {{ width: 100%; overflow-x: auto; }}
    .eyebrow {{ font-family: 'Geist Mono', ui-monospace, monospace; font-size: 0.66rem; font-weight: 500;
               letter-spacing: 0.18em; text-transform: uppercase; color: #4f5d75; margin-bottom: 0.5rem; }}
    h1 {{ font-family: 'Instrument Serif', serif; font-size: clamp(1.5rem, 2.4vw + 0.75rem, 2rem); font-weight: 400;
         letter-spacing: -0.02em; line-height: 1.15; margin-bottom: 1.5rem; }}
    svg {{ width: 100%; min-width: {w}px; display: block; }}
    @media print {{ .diagram-container {{ overflow-x: visible; }} svg {{ min-width: 0; }} }}
  </style>
</head>
<body>
  <div class="frame">
    <p class="eyebrow">QC flow · AeroViz RawDataReader · {name}</p>
    <h1>{code} quality control</h1>
    <div class="diagram-container">
{svg}
    </div>
  </div>
</body>
</html>
'''

BARE = '''<!DOCTYPE html><html><head><meta charset="UTF-8"><link href="{fonts}" rel="stylesheet">
<style>html,body{{margin:0;padding:0;background:#f5f5f5}} svg{{display:block;width:{w}px}}</style></head>
<body>{svg}</body></html>'''


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--no-png', action='store_true')
    ap.add_argument('only', nargs='*', help='instrument codes (default: all)')
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    codes = args.only or list(INSTRUMENTS)
    for code in codes:
        slug = f'qc-flow-{code.lower()}'
        svg, h = build_svg(code, slug)
        (OUT / f'{code}.html').write_text(
            PAGE.format(code=code, name=esc(INSTRUMENTS[code][0]), fonts=FONTS, w=W, svg=svg),
            encoding='utf-8')
        if args.no_png:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            bare = Path(tmp) / 'bare.html'
            bare.write_text(BARE.format(fonts=FONTS, w=W, svg=svg), encoding='utf-8')
            subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars',
                            '--force-device-scale-factor=2', f'--window-size={W},{h}',
                            '--virtual-time-budget=4000', f'--screenshot={OUT / f"{code}.png"}',
                            bare.as_uri()], check=True, capture_output=True)
        print(f'{code}: {OUT / f"{code}.html"} + .png')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
