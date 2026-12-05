"""ex4_battery_power_path: a 4-layer 50 A battery power path (own design, not from any third-party board).

80 x 50 mm, 2 oz outer / 1 oz inner copper. Battery- terminal J1 and load terminal J2 are 8 mm plated holes.
All four layers carry a 30 mm wide BAT- pour (stitched with 0.4/0.8 mm vias on a 2 mm pitch); the two outer pours
have a slot pair that leaves an 8 mm wide neck in the middle (where a sense shunt would sit), so the current has to
move to the inner planes to get past it.
"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pcbnew
import make_examples as M
from make_examples import MM, new_board, outline, footprint, zone, via

NAME = "ex4_battery_power_path"
CU = [70, 35, 35, 70]
DIEL = [0.2, 0.99, 0.2]


def build():
    b = new_board(4, 1.6)
    outline(b, 0, 0, 80, 50)
    for ref, x in (("J1", 10), ("J2", 70)):
        fp = footprint(b, ref, x, 25, [(1, 0, 0, 8, 8, "BATN", 5.0)], value="terminal")
        fp.Reference().SetVisible(False); fp.Value().SetVisible(False)
    slots = [[(38, 10), (42, 10), (42, 21), (38, 21)], [(38, 29), (42, 29), (42, 40), (38, 40)]]
    pour = [(4, 10), (76, 10), (76, 40), (4, 40)]
    zone(b, pour, pcbnew.F_Cu, "BATN", thermal=False, holes=slots)
    zone(b, pour, pcbnew.B_Cu, "BATN", thermal=False, holes=slots)
    zone(b, pour, pcbnew.In1_Cu, "BATN", thermal=False)
    zone(b, pour, pcbnew.In2_Cu, "BATN", thermal=False)
    for x in range(16, 35, 2):
        for y in range(12, 39, 2):
            if abs(x - 10) < 6 and abs(y - 25) < 6:
                continue
            via(b, x, y, "BATN", 0.4, 0.8)
    for x in range(46, 65, 2):
        for y in range(12, 39, 2):
            if abs(x - 70) < 6 and abs(y - 25) < 6:
                continue
            via(b, x, y, "BATN", 0.4, 0.8)
    for x in (37, 43):                 # vias in the neck region, one column either side of the slots
        for y in (22, 24, 26, 28):
            via(b, x, y, "BATN", 0.4, 0.8)
    return b


if __name__ == "__main__":
    path = M.finish(build(), NAME)
    print("stackup:", M.add_stackup(path, CU, DIEL))
