"""Build the KCD reference test board (100 x 100 mm, 4 copper layers) with the KiCad pcbnew Python API.

Stackup (stated in the file and on the silkscreen): F.Cu 35 um (1 oz), In1.Cu 17.5 um (0.5 oz), In2.Cu 17.5 um
(0.5 oz), B.Cu 35 um (1 oz); FR4 0.2 / 1.095 / 0.2 mm; 1.6 mm overall.

Tests (every test is its own net, with a source pad and a sink pad):
  T0_25 T0_5 T1 T2 T5     straight F.Cu traces 0.25/0.5/1/2/5 mm wide, 40 mm pad centre to centre
  NECK                    2 mm wide polygon with a 0.5 mm x 4 mm neck (filled zone, sharp corners)
  CORNER                  2 mm trace with a 90 degree corner
  STEP                    3 mm wide polygon stepping down to 1 mm (filled zone, sharp corners)
  ZONE10                  10 mm wide filled F.Cu zone running across the board
  VIA1 / VIA4 / VIA25     F.Cu -> B.Cu -> F.Cu through-via transitions with 1, 2x2 and 5x5 vias per end
  VIA4B                   F.Cu -> In1.Cu -> F.Cu with 2x2 blind vias per end (0.5 oz inner layer)
"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pcbnew
import make_examples as M
from make_examples import MM, V, new_board, net, outline, footprint, track, via, zone

NAME = "kcd_test_board"
CU = [35, 17.5, 17.5, 35]
DIEL = [0.2, 1.095, 0.2]

# test table used by make_testboard_analysis.py as well (name, net, ref A, ref B, current A, description)
TESTS = [
    ("S0.25", "T0_25", "S025A", "S025B", 1.0, "0.25 mm trace"),
    ("S0.5", "T0_5", "S05A", "S05B", 2.0, "0.5 mm trace"),
    ("S1", "T1", "S1A", "S1B", 4.0, "1 mm trace"),
    ("S2", "T2", "S2A", "S2B", 8.0, "2 mm trace"),
    ("S5", "T5", "S5A", "S5B", 20.0, "5 mm trace"),
    ("NECK", "NECK", "NECKA", "NECKB", 3.0, "2 mm trace, 0.5 mm x 4 mm neck"),
    ("CORNER", "CORNER", "CORA", "CORB", 3.0, "2 mm trace, 90 degree corner"),
    ("STEP", "STEP", "STEPA", "STEPB", 3.0, "3 mm to 1 mm width step"),
    ("ZONE10", "ZONE10", "ZONEA", "ZONEB", 20.0, "10 mm wide zone, 98 mm long"),
    ("VIA1", "VIA1", "V1A", "V1B", 4.0, "1 via per end, F.Cu-B.Cu"),
    ("VIA4", "VIA4", "V4A", "V4B", 4.0, "2x2 vias per end, F.Cu-B.Cu"),
    ("VIA25", "VIA25", "V25A", "V25B", 4.0, "5x5 vias per end, F.Cu-B.Cu"),
    ("VIA4B", "VIA4B", "V4BA", "V4BB", 4.0, "2x2 blind vias per end, F.Cu-In1.Cu"),
]


def label(b, text, x, y, size=1.0, layer=pcbnew.F_SilkS, halign=pcbnew.GR_TEXT_H_ALIGN_LEFT):
    t = pcbnew.PCB_TEXT(b)
    t.SetText(text); t.SetPosition(V(x, y)); t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size))); t.SetTextThickness(MM(size * 0.15))
    t.SetHorizJustify(halign)
    if layer == pcbnew.B_SilkS:
        t.SetMirrored(True)
    b.Add(t)


def pad_fp(b, ref, x, y, w, h, nn):
    fp = footprint(b, ref, x, y, [(1, 0, 0, w, h, nn, "smd")])
    fp.Reference().SetVisible(False); fp.Value().SetVisible(False)
    return fp


def build():
    b = new_board(4, 1.6)
    outline(b, 0, 0, 100, 100)
    F, B, I1 = pcbnew.F_Cu, pcbnew.B_Cu, pcbnew.In1_Cu

    # --- straight traces (x 6 .. 46, pad 2 mm long in x, pad height = max(width, 1 mm))
    for (nm, nn, ra, rb, I, d), y, w in zip(TESTS[:5], (6, 11, 17, 24, 33), (0.25, 0.5, 1, 2, 5)):
        ph = max(w, 1.0)
        pad_fp(b, ra, 6, y, 2, ph, nn); pad_fp(b, rb, 46, y, 2, ph, nn)
        track(b, [(6, y), (46, y)], w, F, nn)
        label(b, f"{nm.replace('S', '')} mm  {I:g} A", 10, y - ph / 2 - 1.3, 0.9)
    # --- NECK
    pad_fp(b, "NECKA", 56, 7, 2, 2, "NECK"); pad_fp(b, "NECKB", 94, 7, 2, 2, "NECK")
    # NECK and STEP are drawn as filled polygons (sharp corners; round track caps would taper the transition)
    zone(b, [(56, 6), (73, 6), (73, 6.75), (77, 6.75), (77, 6), (94, 6), (94, 8), (77, 8), (77, 7.25), (73, 7.25),
             (73, 8), (56, 8)], F, "NECK", thermal=False, clearance=0.25)
    label(b, "NECK 2>0.5>2 mm  3 A", 56, 3.2, 0.9)
    # --- CORNER (horizontal 2 mm from x=56 to the corner at x=84, then down to y=28)
    pad_fp(b, "CORA", 56, 16, 2, 2, "CORNER"); pad_fp(b, "CORB", 84, 28, 2, 2, "CORNER")
    track(b, [(56, 16), (84, 16), (84, 28)], 2.0, F, "CORNER")
    label(b, "CORNER 2 mm  3 A", 56, 12.2, 0.9)
    # --- STEP 3 mm -> 1 mm at x = 84
    pad_fp(b, "STEPA", 56, 35, 2, 3, "STEP"); pad_fp(b, "STEPB", 94, 35, 2, 1.5, "STEP")
    zone(b, [(56, 33.5), (84, 33.5), (84, 34.5), (94, 34.5), (94, 35.5), (84, 35.5), (84, 36.5), (56, 36.5)],
         F, "STEP", thermal=False, clearance=0.25)
    label(b, "STEP 3>1 mm  3 A", 56, 31.0, 0.9)

    # --- ZONE10: 10 mm wide F.Cu zone, x 1..99, y 41..51, 4 x 10 mm pads at x=5 and x=95
    zone(b, [(1, 41), (99, 41), (99, 51), (1, 51)], F, "ZONE10", thermal=False, clearance=0.25)
    pad_fp(b, "ZONEA", 5, 46, 4, 10, "ZONE10"); pad_fp(b, "ZONEB", 95, 46, 4, 10, "ZONE10")
    label(b, "ZONE10: 10 mm wide pour  20 A", 26, 38.2, 1.0)

    # --- via tests (5 mm wide traces, pads 4 x 5 mm at x = 8 / 92, via groups at x = 24 / 76)
    def group(kind, x, y, nn, **kw):
        if kind == 1:
            pts = [(0, 0)]
        elif kind == 4:
            pts = [(-0.75, -0.75), (0.75, -0.75), (-0.75, 0.75), (0.75, 0.75)]
        else:
            pts = [(i - 2, j - 2) for i in range(5) for j in range(5)]
        for dx, dy in pts:
            via(b, x + dx, y + dy, nn, 0.3, 0.6, **kw)

    rows = [("VIA1", 1, 62, False, "VIA1: 1 via per end  4 A"), ("VIA4", 4, 73.5, False, "VIA4: 2x2 vias per end  4 A"),
            ("VIA25", 25, 85, False, "VIA25: 5x5 vias per end  4 A"),
            ("VIA4B", 4, 96, True, "VIA4B: 2x2 blind F-In1 vias per end  4 A")]
    for nn, n, y, blind, txt in rows:
        ra, rb = [t for t in TESTS if t[1] == nn][0][2:4]
        pad_fp(b, ra, 8, y, 4, 5, nn); pad_fp(b, rb, 92, y, 4, 5, nn)
        low = I1 if blind else B
        # trace ends reach 2 mm past the via-group centres so that the corner vias of the 5x5 array sit on copper
        track(b, [(8, y), (26, y)], 5.0, F, nn)
        track(b, [(22, y), (78, y)], 5.0, low, nn)
        track(b, [(74, y), (92, y)], 5.0, F, nn)
        kw = dict(top=F, bot=I1, blind=True) if blind else {}
        group(n, 24, y, nn, **kw); group(n, 76, y, nn, **kw)
        label(b, txt, 28, y - 4.4, 0.9)
    label(b, "KCD TEST BOARD  100x100 mm  4L", 56, 53.4, 0.9)
    label(b, "1oz out / 0.5oz in  FR4 1.6 mm", 56, 55.6, 0.9)
    label(b, "numerical test currents, not a design", 56, 57.8, 0.9)
    label(b, "KCD TEST BOARD  B.Cu 1 oz", 94, 55.5, 1.0, layer=pcbnew.B_SilkS)
    return b


def main():
    b = build()
    path = M.finish(b, NAME)
    print("stackup:", M.add_stackup(path, CU, DIEL))
    return path


if __name__ == "__main__":
    main()
