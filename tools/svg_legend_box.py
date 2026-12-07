"""Move the legend of an archify-exported SVG into a box in the top-right corner and trim the canvas.

archify always places the legend in a row under the diagram. For README diagrams with free space at the
top right, this script moves that legend group (``<g data-legend="">``) into a framed box there, lists the
entries vertically, and removes the legend band at the bottom. Colors use the SVG's own CSS variables, so
light and dark themes keep working.

Usage:
    uv run python tools/svg_legend_box.py docs/images/<name>.svg [--margin 24] [--top 40]
The box must not cover diagram content; check the result at the document width.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

LEGEND_RE = re.compile(r'<g data-legend="">.*?\n\s*</g>\s*\n(?=\s*</svg>)', re.S)
ENTRY_RE = re.compile(
    r'<g data-legend-semantic-kind="(?P<kind>[^"]+)"[^>]*data-legend-width="(?P<w>[\d.]+)">\s*'
    r'<rect [^>]*class="(?P<cls>[^"]+)"[^>]*/>\s*<text [^>]*>(?P<label>[^<]*)</text>\s*</g>', re.S)
TITLE_RE = re.compile(r'<text [^>]*font-weight="650">(?P<title>[^<]*)</text>')
ROW, PAD = 16, 12


def legend_box(svg: str, margin: float, top: float) -> str:
    m = LEGEND_RE.search(svg)
    if not m:
        raise SystemExit("no archify legend group found")
    block = m.group(0)
    title = TITLE_RE.search(block).group("title")
    entries = [e.groupdict() for e in ENTRY_RE.finditer(block)]
    if not entries:
        raise SystemExit("legend has no entries")
    legend_top = min(float(y) for y in re.findall(r' y="([\d.]+)"', block))

    vb = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg)
    width, height = float(vb.group(1)), float(vb.group(2))
    box_w = max(float(e["w"]) for e in entries) + 2 * PAD
    box_h = PAD + 14 + len(entries) * ROW + PAD // 2
    bx, by = width - margin - box_w, top

    rows = [f'<g data-legend="" data-legend-box="">',
            f'  <rect x="{bx:g}" y="{by:g}" width="{box_w:g}" height="{box_h:g}" rx="8" '
            f'style="fill: var(--mask); stroke: var(--panel-border); stroke-width: 1;"/>',
            f'  <text x="{bx + PAD:g}" y="{by + PAD + 8:g}" class="t-primary" font-size="12" font-weight="650">{title}</text>']
    for i, e in enumerate(entries):
        y = by + PAD + 14 + i * ROW
        rows.append(f'  <g data-legend-semantic-kind="{e["kind"]}">'
                    f'<rect x="{bx + PAD:g}" y="{y + 3:g}" width="16" height="10" rx="2.5" class="{e["cls"]}" stroke-width="1"/>'
                    f'<text x="{bx + PAD + 22:g}" y="{y + 12:g}" class="t-muted" font-size="10" font-weight="500">{e["label"]}</text></g>')
    rows.append("</g>\n")
    svg = svg.replace(block, "\n".join(rows))

    # Drop the legend band: the canvas ends a little above where the legend title used to be.
    new_h = round(legend_top - 20)
    if new_h < by + box_h + margin:
        raise SystemExit("not enough height for the legend box")
    svg = re.sub(r'viewBox="0 0 ([\d.]+) [\d.]+"', lambda v: f'viewBox="0 0 {v.group(1)} {new_h}"', svg, count=1)
    svg = re.sub(r'(<svg [^>]*?)height="[\d.]+"', lambda v: f'{v.group(1)}height="{new_h}"', svg, count=1)
    svg = re.sub(r'(<svg [^>]*?style="[^"]*?)height: [\d.]+px', lambda v: f'{v.group(1)}height: {new_h}px', svg, count=1)
    svg = re.sub(r'(<rect x="0" y="0" width="[\d.]+" )height="[\d.]+"( class="c-bg-rect")',
                 lambda v: f'{v.group(1)}height="{new_h}"{v.group(2)}', svg, count=1)
    return svg


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("svg", type=Path)
    ap.add_argument("--margin", type=float, default=24)
    ap.add_argument("--top", type=float, default=40)
    a = ap.parse_args()
    a.svg.write_text(legend_box(a.svg.read_text(encoding="utf-8"), a.margin, a.top), encoding="utf-8")
    print(f"legend box written: {a.svg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
