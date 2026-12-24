"""Generate the purpose-built example boards with the KiCad pcbnew Python API (KiCad 9).

  examples/ex1_straight_trace/      1 mm x 30 mm trace, 1 oz, pads at both ends (analytic check)
  examples/ex2_buck_output/         2-layer buck output: pours on F.Cu and B.Cu, stitching vias, neck,
                                    one load on the bottom side
  examples/ex3_4layer_pdn/          4-layer: PTH input connector, In2.Cu 3V3 plane with a cut-out,
                                    via arrays, a blind via pair F.Cu->In1.Cu, three loads
"""
import os, sys
import pcbnew

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "examples"))
MM = pcbnew.FromMM


def V(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


def new_board(nlayers=2, thickness=1.6):
    b = pcbnew.NewBoard("tmp.kicad_pcb") if hasattr(pcbnew, "NewBoard") else pcbnew.BOARD()
    b.SetCopperLayerCount(nlayers)
    ds = b.GetDesignSettings()
    ds.SetBoardThickness(MM(thickness))
    return b


def net(b, name):
    n = b.FindNet(name)
    if n is None:
        n = pcbnew.NETINFO_ITEM(b, name)
        b.Add(n)
    return n


def outline(b, x0, y0, x1, y1):
    for (a, c) in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(V(*a)); s.SetEnd(V(*c))
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(MM(0.1)); b.Add(s)


def footprint(b, ref, x, y, pads, layer=pcbnew.F_Cu, value=""):
    """pads: list of (number, dx, dy, w, h, netname, kind) kind = smd|pth(drill)"""
    fp = pcbnew.FOOTPRINT(b)
    fp.SetReference(ref); fp.SetValue(value or ref)
    fp.SetPosition(V(x, y))
    b.Add(fp)
    for num, dx, dy, w, h, nn, kind in pads:
        p = pcbnew.PAD(fp)
        p.SetNumber(str(num))
        if kind == "smd":
            p.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
            p.SetShape(pcbnew.PAD_SHAPE_RECT)
            p.SetLayerSet(pcbnew.PAD.SMDMask())
        else:
            p.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
            p.SetShape(pcbnew.PAD_SHAPE_CIRCLE)
            p.SetDrillSize(pcbnew.VECTOR2I(MM(kind), MM(kind)))
            p.SetLayerSet(pcbnew.PAD.PTHMask())
        p.SetSize(pcbnew.VECTOR2I(MM(w), MM(h)))
        p.SetPosition(V(x + dx, y + dy))
        if nn:
            p.SetNet(net(b, nn))
        fp.Add(p)
    if layer == pcbnew.B_Cu:
        fp.Flip(fp.GetPosition(), False)
    return fp


def track(b, pts, w, layer, nn):
    for a, c in zip(pts[:-1], pts[1:]):
        t = pcbnew.PCB_TRACK(b); t.SetStart(V(*a)); t.SetEnd(V(*c)); t.SetWidth(MM(w)); t.SetLayer(layer)
        t.SetNet(net(b, nn)); b.Add(t)


def via(b, x, y, nn, drill=0.3, dia=0.6, top=pcbnew.F_Cu, bot=pcbnew.B_Cu, blind=False):
    v = pcbnew.PCB_VIA(b); v.SetPosition(V(x, y)); v.SetDrill(MM(drill)); v.SetFrontWidth(MM(dia))
    if blind:
        # KiCad 9: VIATYPE_BLIND_BURIED; KiCad 10 split it into VIATYPE_BLIND / VIATYPE_BURIED
        vt = getattr(pcbnew, "VIATYPE_BLIND_BURIED", None)
        if vt is None:
            outer = (pcbnew.F_Cu, pcbnew.B_Cu)
            vt = pcbnew.VIATYPE_BLIND if top in outer or bot in outer else pcbnew.VIATYPE_BURIED
        v.SetViaType(vt)
    v.SetLayerPair(top, bot); v.SetNet(net(b, nn)); b.Add(v)
    return v


def zone(b, pts, layer, nn, clearance=0.25, min_w=0.2, thermal=True, priority=0, holes=()):
    z = pcbnew.ZONE(b)
    z.SetLayer(layer); z.SetNet(net(b, nn))
    ol = z.Outline()
    ol.NewOutline()
    for x, y in pts:
        ol.Append(MM(x), MM(y))
    for hi, hole in enumerate(holes):
        ol.NewHole()
        for x, y in hole:
            ol.Append(MM(x), MM(y), -1, hi)
    z.SetLocalClearance(MM(clearance))
    z.SetMinThickness(MM(min_w))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL if thermal else pcbnew.ZONE_CONNECTION_FULL)
    z.SetAssignedPriority(priority)
    b.Add(z)
    return z


def finish(b, name):
    d = os.path.join(ROOT, name); os.makedirs(d, exist_ok=True)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    path = os.path.join(d, name + ".kicad_pcb")
    b.SetFileName(path)
    pcbnew.SaveBoard(path, b)
    # minimal project file so KiCad opens it as a project
    with open(os.path.join(d, name + ".kicad_pro"), "w") as f:
        f.write('{"meta": {"filename": "%s.kicad_pro", "version": 1}}\n' % name)
    print("wrote", path)
    return path


def ex1():
    b = new_board(2)
    outline(b, 0, 0, 40, 10)
    footprint(b, "J1", 3, 5, [(1, 0, 0, 3, 2, "VBUS", "smd")])
    footprint(b, "J2", 37, 5, [(1, 0, 0, 3, 2, "VBUS", "smd")])
    track(b, [(3, 5), (37, 5)], 1.0, pcbnew.F_Cu, "VBUS")
    return finish(b, "ex1_straight_trace")


def ex2():
    b = new_board(2)
    outline(b, 0, 0, 60, 40)
    # buck: inductor L1 output pad (source), output caps, two loads; GND not modelled here
    footprint(b, "L1", 8, 20, [(1, -2.5, 0, 3.0, 4.0, "SW", "smd"), (2, 2.5, 0, 3.0, 4.0, "VOUT", "smd")], value="4.7uH")
    footprint(b, "C1", 16, 12, [(1, 0, -1, 1.6, 1.4, "VOUT", "smd"), (2, 0, 1, 1.6, 1.4, "GND", "smd")], value="22uF")
    footprint(b, "C2", 16, 28, [(1, 0, 1, 1.6, 1.4, "VOUT", "smd"), (2, 0, -1, 1.6, 1.4, "GND", "smd")], value="22uF")
    footprint(b, "U2", 50, 10, [(1, -2, 0, 2.0, 2.5, "VOUT", "smd"), (2, 2, 0, 2.0, 2.5, "GND", "smd")], value="LOAD_A")
    footprint(b, "U3", 50, 31, [(1, -2, 0, 2.0, 2.5, "VOUT", "smd"), (2, 2, 0, 2.0, 2.5, "GND", "smd")],
              layer=pcbnew.B_Cu, value="LOAD_B (bottom)")
    # F.Cu VOUT pour with a neck between x=28..34
    zone(b, [(9.5, 4), (26, 4), (30, 14), (32, 14), (34, 4), (56, 4), (56, 17), (34, 17), (32, 19), (30, 19), (26, 36),
             (9.5, 36)], pcbnew.F_Cu, "VOUT", thermal=False)
    # B.Cu VOUT pour around the bottom load and part of the board
    zone(b, [(20, 22), (57, 22), (57, 37), (20, 37)], pcbnew.B_Cu, "VOUT", thermal=False)
    for x in (22, 24, 26):
        for y in (25, 28, 31, 34):
            via(b, x, y, "VOUT")
    for x in (44, 46):
        for y in (28, 31, 34):
            via(b, x, y, "VOUT", 0.3, 0.6)
    return finish(b, "ex2_buck_output")


def ex3():
    b = new_board(4)
    outline(b, 0, 0, 80, 50)
    for lid, nm in ((pcbnew.In1_Cu, "In1.Cu"), (pcbnew.In2_Cu, "In2.Cu")):
        pass
    # PTH input connector J1 (3V3 pin 1, GND pin 2)
    footprint(b, "J1", 6, 25, [(1, 0, -2.54, 2.2, 2.2, "+3V3", 1.1), (2, 0, 2.54, 2.2, 2.2, "GND", 1.1)], value="IN")
    # loads
    footprint(b, "U1", 40, 12, [(i + 1, -3 + 2 * i, 0, 1.2, 2.0, "+3V3", "smd") for i in range(4)], value="FPGA core")
    footprint(b, "U2", 68, 38, [(1, -1.5, 0, 1.6, 2.0, "+3V3", "smd"), (2, 1.5, 0, 1.6, 2.0, "GND", "smd")], value="LDO in")
    footprint(b, "U4", 66, 12, [(1, 0, 0, 2.5, 2.5, "+3V3", "smd")], value="RF PA")
    # In2.Cu 3V3 plane with a long slot cut-out (splits plane, forces current around it)
    zone(b, [(2, 2), (78, 2), (78, 48), (2, 48)], pcbnew.In2_Cu, "+3V3", thermal=True,
         holes=[[(30, 18), (34, 18), (34, 46), (30, 46)]])
    # F.Cu short 3V3 tracks from pads to vias
    for i in range(4):
        x = 37 + 2 * i
        track(b, [(x, 12), (x, 15)], 0.6, pcbnew.F_Cu, "+3V3"); via(b, x, 15.2, "+3V3", 0.3, 0.6)
    track(b, [(66.5, 38), (66.5, 41)], 0.8, pcbnew.F_Cu, "+3V3"); via(b, 66.5, 41.3, "+3V3", 0.3, 0.6)
    # RF PA fed through a blind via pair F.Cu->In1.Cu then In1.Cu track to through vias near the plane
    via(b, 66, 15.5, "+3V3", 0.2, 0.45, pcbnew.F_Cu, pcbnew.In1_Cu, blind=True)
    track(b, [(66, 12), (66, 15.5)], 0.8, pcbnew.F_Cu, "+3V3")
    track(b, [(66, 15.5), (60, 15.5), (60, 22)], 1.0, pcbnew.In1_Cu, "+3V3")
    for yy in (21.0, 22.2):
        via(b, 60, yy, "+3V3", 0.3, 0.6)
    # connector side: F.Cu fan-out to the PTH plus via ring into the plane (PTH already reaches In2)
    track(b, [(6, 22.46), (12, 22.46)], 2.0, pcbnew.F_Cu, "+3V3")
    for y in (21.5, 23.4):
        via(b, 12.5, y, "+3V3", 0.4, 0.8)
    # GND plane on In1.Cu (not analysed, gives the board realistic content)
    zone(b, [(2, 2), (78, 2), (78, 48), (2, 48)], pcbnew.In1_Cu, "GND", thermal=True)
    return finish(b, "ex3_4layer_pdn")


if __name__ == "__main__":
    ex1(); ex2(); ex3()


def add_stackup(path, cu_um, diel_mm):
    """Insert a (stackup ...) block (pcbnew SWIG in KiCad 9 does not expose BOARD_STACKUP)."""
    names = ["F.Cu"] + [f"In{i}.Cu" for i in range(1, len(cu_um) - 1)] + ["B.Cu"]
    L = ['\t\t(stackup',
         '\t\t\t(layer "F.SilkS" (type "Top Silk Screen"))',
         '\t\t\t(layer "F.Paste" (type "Top Solder Paste"))',
         '\t\t\t(layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))']
    for i, (nm, t) in enumerate(zip(names, cu_um)):
        L.append(f'\t\t\t(layer "{nm}" (type "copper") (thickness {t / 1000:.4f}))')
        if i < len(diel_mm):
            typ = "core" if i % 2 == 0 else "prepreg"
            L.append(f'\t\t\t(layer "dielectric {i + 1}" (type "{typ}") (thickness {diel_mm[i]}) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))')
    L += ['\t\t\t(layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.01))',
          '\t\t\t(layer "B.Paste" (type "Bottom Solder Paste"))',
          '\t\t\t(layer "B.SilkS" (type "Bottom Silk Screen"))',
          '\t\t\t(copper_finish "None")', '\t\t\t(dielectric_constraints no)', '\t\t)']
    s = open(path).read()
    s = s.replace("\t(setup\n", "\t(setup\n" + "\n".join(L) + "\n", 1)
    open(path, "w").write(s)
    b = pcbnew.LoadBoard(path)           # round-trip through KiCad to normalise the file
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    pcbnew.SaveBoard(path, b)
    return b.GetDesignSettings().m_HasStackup


if __name__ == "__main__" and len(sys.argv) == 1:
    print(add_stackup(os.path.join(ROOT, "ex1_straight_trace", "ex1_straight_trace.kicad_pcb"), [35, 35], [1.51]))
    print(add_stackup(os.path.join(ROOT, "ex2_buck_output", "ex2_buck_output.kicad_pcb"), [70, 70], [1.46]))
    print(add_stackup(os.path.join(ROOT, "ex3_4layer_pdn", "ex3_4layer_pdn.kicad_pcb"), [35, 35, 35, 35], [0.2104, 1.065, 0.2104]))
