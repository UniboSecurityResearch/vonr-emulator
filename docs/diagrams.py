#!/usr/bin/env python3
"""Diagrams of the documentation (SVG, light and dark through prefers-color-scheme), from topology.py:

    python3 docs/diagrams.py [DIR]      -> DIR/topology.svg, DIR/roaming.svg (default docs/img)
"""
import os
import sys
from html import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "img")
sys.path.insert(0, os.path.join(ROOT, "lab", "shared", "py"))
import topology as t  # noqa: E402

STYLE = """<style>
  .bg { fill: #ffffff; } .op { fill: #f3f6fb; stroke: #9db0cc; } .ipx { fill: #fbf3e6; stroke: #d6a85c; }
  .core { fill: #dde8f7; stroke: #6f8fbf; } .ims { fill: #e3f2e6; stroke: #6aa678; } .svc { fill: #f2e6f7; stroke: #a07cb8; }
  .bdr { fill: #fde9d9; stroke: #d08a4f; } .ran { fill: #eceff3; stroke: #8a96a8; } .ext { fill: #f7f0d8; stroke: #c4a647; }
  .t { font: 12px sans-serif; fill: #1d2430; } .h { font: bold 14px sans-serif; fill: #1d2430; }
  .s { font: 11px sans-serif; fill: #4a5568; } .ln { stroke: #7a8699; stroke-width: 1.4; fill: none; }
  .rm { stroke: #c0392b; stroke-width: 1.6; fill: none; stroke-dasharray: 5 4; }
  @media (prefers-color-scheme: dark) {
    .bg { fill: #161b22; } .op { fill: #1d2430; stroke: #4b5b75; } .ipx { fill: #2b2417; stroke: #8a6a33; }
    .core { fill: #23324a; stroke: #4f6f9f; } .ims { fill: #1f3527; stroke: #4f8a5d; } .svc { fill: #33263d; stroke: #8a68a0; }
    .bdr { fill: #3a2a1d; stroke: #b07040; } .ran { fill: #262b33; stroke: #6b778a; } .ext { fill: #352f1b; stroke: #a08937; }
    .t, .h { fill: #e6edf3; } .s { fill: #a8b3c2; } .ln { stroke: #8b96a8; } .rm { stroke: #e06c5c; }
  }
</style>"""


class Svg:
    def __init__(self, w, h):
        self.w, self.h, self.parts = w, h, []

    def rect(self, x, y, w, h, cls, r=6):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" class="{cls}"/>')

    def text(self, x, y, s, cls="t", anchor="middle"):
        self.parts.append(f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}">{escape(s)}</text>')

    def line(self, pts, cls="ln", arrow=False):
        d = " ".join(f"{'M' if i == 0 else 'L'}{x},{y}" for i, (x, y) in enumerate(pts))
        self.parts.append(f'<path d="{d}" class="{cls}"' + (' marker-end="url(#a)"' if arrow else "") + "/>")

    def chip(self, x, y, w, label, cls):
        self.rect(x, y, w, 24, cls, 4)
        self.text(x + w / 2, y + 16, label)

    def save(self, path, title):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" '
                    f'height="{self.h}" role="img" aria-label="{escape(title)}">\n<title>{escape(title)}</title>\n'
                    f'{STYLE}\n<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
                    f'markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" class="t"/></marker></defs>\n'
                    f'<rect width="100%" height="100%" class="bg"/>\n' + "\n".join(self.parts) + "\n</svg>\n")


def operator_box(svg, x, y, op):
    o = t.OPERATORS[op]
    w = 300
    svg.rect(x, y, w, 330, "op")
    svg.text(x + w / 2, y + 22, f"{o['name']}  ·  PLMN {o['mcc']}/{o['mnc']}", "h")
    svg.text(x + w / 2, y + 40, t.ims_domain(op), "s")
    rows = [
        ("5G core", "core", ["AMF", "SMF", "UPF", "AUSF", "UDM", "PCF", "NRF"]),
        ("RAN", "ran", ["gNB", f"{o['ues']} UEs"] + (["roamers"] if any(v == op for _h, v, _n in t.ROAMING) else [])),
        ("IMS core", "ims", ["P-CSCF", "I-CSCF", "S-CSCF", "HSS"]),
        ("application servers", "svc", ["MTAS", "ASLI", "BCCAS", "MRF", "E-CSCF"]),
        ("gateways and border", "bdr", ["GTW", "MSC", "ATCF", "IBCF"]),
    ]
    yy = y + 56
    for title, cls, chips in rows:
        svg.text(x + 12, yy + 2, title, "s", "start")
        cx = x + 12
        for c in chips:
            cw = max(36, 8 + 7 * len(c))
            svg.chip(cx, yy + 8, cw, c, cls)
            cx += cw + 5
        yy += 54
    return x + w / 2


def topology():
    ops = list(t.OPERATORS)
    svg = Svg(1000, 600)
    xs = [20 + i * 330 for i in range(len(ops))]
    centres = [operator_box(svg, x, 20, op) for x, op in zip(xs, ops)]
    # inter-operator network
    svg.rect(20, 440, 960, 46, "ipx")
    svg.text(500, 468, "ipx: inter-operator network (IBCFs, core routers, PSTN emulator)", "h")
    for c in centres:
        svg.line([(c, 350), (c, 440)])
    svg.rect(380, 520, 240, 56, "ext")
    svg.text(500, 543, "PSTN emulator", "h")
    svg.text(500, 562, f"fixed lines {t.PSTN_PREFIX}NN · PSAP {' '.join(t.EMERGENCY)}", "s")
    svg.line([(500, 486), (500, 520)])
    # roaming: from the home operator to the visited one, the label next to the home end
    for i, (h, v, n) in enumerate(t.ROAMING):
        hi, vi = ops.index(h), ops.index(v)
        y = 372 + 22 * i
        svg.line([(centres[hi], y), (centres[vi], y)], "rm", arrow=True)
        left = centres[hi] > centres[vi]
        svg.text(centres[hi] + (-8 if left else 8), y - 4, f"{n} {h.upper()} subscriber{'s' if n > 1 else ''} roaming in "
                 f"{v.upper()}", "s", "end" if left else "start")
    svg.save(os.path.join(OUT, "topology.svg"), "Operators, inter-operator network and roaming")


def roaming():
    svg = Svg(1000, 175)
    nodes = [("UE", "ran"), ("P-CSCF (v)", "ims"), ("ATCF (v)", "bdr"), ("IBCF (v)", "bdr"), ("IBCF (h)", "bdr"),
             ("S-CSCF (h)", "ims"), ("iFCs (h)", "svc")]
    x = 20
    pos = []
    for label, cls in nodes:
        svg.chip(x, 70, 110, label, cls)
        pos.append(x)
        x += 140
    for a, b in zip(pos, pos[1:]):
        svg.line([(a + 110, 82), (b, 82)], arrow=True)
    svg.rect(20, 20, 520, 30, "op")
    svg.text(280, 40, "visited network: the RAN, the P-CSCF and the ATCF (local breakout of the ims DNN)", "s")
    svg.rect(580, 20, 400, 30, "op")
    svg.text(780, 40, "home network: IMS registration, S-CSCF and services", "s")
    svg.text(500, 130, "REGISTER and originating sessions; the terminating ones follow the Path back to the UE", "s")
    svg.text(500, 155, "IBCFs on ipx with topology hiding; emergency sessions stay in the visited network (E-CSCF)", "s")
    svg.save(os.path.join(OUT, "roaming.svg"), "IMS roaming with the visited P-CSCF")


if __name__ == "__main__":
    topology()
    roaming()
    print(f"{OUT}/topology.svg, {OUT}/roaming.svg")
