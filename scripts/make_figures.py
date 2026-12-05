"""Render the light-background A4 print figures (170 mm / 82 mm wide, 300 dpi) from real solver runs,
plus the validation chart. Output: <out>/print/*.png (+ .pdf) and <out>/key_numbers.json"""
import json, math, os, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.join(ROOT, "tests"))
from kicad_current_density.loader import load
from kicad_current_density.contacts import parse_spec
from kicad_current_density.solver import solve, Settings
from kicad_current_density import report, physics

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "screenshots")
PR = os.path.join(OUT, "print"); os.makedirs(PR, exist_ok=True)
EX = os.path.join(ROOT, "examples")
key = {}

CASES = [
    ("ex3", os.path.join(EX, "ex3_4layer_pdn", "ex3_4layer_pdn.kicad_pcb"), "+3V3",
     ["J1.1=+8", "U1=-4", "U2.1=-1.5", "U4.1=-2.5"], 0.075, False,
     [("In2.Cu", "j", True), ("In2.Cu", "drop", False), ("In1.Cu", "j", True), ("F.Cu", "j", True)]),
    ("ex2", os.path.join(EX, "ex2_buck_output", "ex2_buck_output.kicad_pcb"), "VOUT",
     ["L1.2=+10", "U2.1=-6", "U3.1=-4"], 0.075, False, [("F.Cu", "j", False), ("B.Cu", "j", False), ("F.Cu", "drop", False)]),
    ("ex1", os.path.join(EX, "ex1_straight_trace", "ex1_straight_trace.kicad_pcb"), "VBUS",
     ["J1.1=+5", "J2.1=-5"], 0.05, False, [("F.Cu", "drop", False)]),
    ("ex4", os.path.join(EX, "ex4_battery_power_path", "ex4_battery_power_path.kicad_pcb"), "BATN",
     ["J1.1=+50", "J2.1=-50"], 0.2, False, [("F.Cu", "j", False), ("In1.Cu", "j", False), ("F.Cu", "drop", False)]),
]
only = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else None
for name, path, net, specs, h, refill, figs in CASES:
    if only and name not in only:
        continue
    snap, _ = load(path, None, refill)
    cs = [parse_spec(snap, s, net) for s in specs]
    r = solve(snap, [net], cs, Settings(cell_mm=h))
    report.write_report(r, os.path.join(OUT, f"{name}_report"), cs, name)
    t = r.totals
    key[name] = {"net": net, "contacts": specs, "cell_mm": h, "layers": r.layers,
                 "thickness_um": {k: v * 1e3 for k, v in r.thickness_mm.items()},
                 "I_A": t["current_a"], "dV_mV": t["delta_v"] * 1e3, "R_mohm": t["r_eff_ohm"] * 1e3,
                 "P_mW": t["power_w"] * 1e3, "P_vias_mW": t["power_vias_w"] * 1e3,
                 "J_peak_A_mm2": t["j_peak_amm2"], "J_peak_layer": t.get("j_peak_layer"),
                 "top_via_A": r.vias[0].current if r.vias else 0, "unknowns": r.info["n_unknowns"],
                 "solve_s": r.info["t_total_s"], "warnings": r.warnings}
    for ln, q, log in figs:
        for w, tag in ((170, ""), (82, "_82mm")):
            if tag and q != "j":
                continue
            fn = os.path.join(PR, f"{name}_{q}_{ln.replace('.', '_')}{tag}.png")
            report.render_figure(r, ln, q, fn, theme="light", log=log, contacts=cs, board_name=name, width_mm=w,
                                 dpi=300, fontsize=8 if w > 100 else 7, metadata=w > 100)
    print(name, json.dumps({k: v for k, v in key[name].items() if k != "warnings"}), flush=True)

if not only or "validation" in only:
    from helpers import plate, end_contacts
    from kicad_current_density.geometry import BoardSnapshot, Shape, Contact, circle_ring, default_layers
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    hs = [0.4, 0.25, 0.1, 0.05, 0.025]
    R0 = physics.rho_at(25) * 0.026 / (1e-3 * 35e-6)
    e1 = [abs(solve(plate(), ["N"], end_contacts(30, 1.0), Settings(cell_mm=h)).totals["r_eff_ohm"] / R0 - 1) * 100 for h in hs]
    a, b_ = 1.0, 8.0
    snap = BoardSnapshot("t", default_layers(2), nets=["N"], shapes=[Shape("F.Cu", "N", [[circle_ring(0, 0, b_ + 1, 256)]])])
    ring = [circle_ring(0, 0, b_ + 1.5, 256), circle_ring(0, 0, b_, 256)]
    Ra = math.log(b_ / a) / (2 * math.pi * physics.sigma_at(25) * 35e-6)
    hs2 = [0.4, 0.2, 0.1, 0.05]
    e2 = []
    for h in hs2:
        cs = [Contact("in", 1, ["F.Cu"], x=0, y=0, diameter=2 * a), Contact("out", -1, ["F.Cu"], polys={"F.Cu": [ring]})]
        e2.append(abs(solve(snap, ["N"], cs, Settings(cell_mm=h)).totals["r_eff_ohm"] / Ra - 1) * 100)
    key["validation"] = {"trace_h_mm": hs, "trace_err_pct": e1, "trace_R0_mohm": R0 * 1e3,
                         "annulus_h_mm": hs2, "annulus_err_pct": e2, "annulus_R0_mohm": Ra * 1e3}
    fig = Figure(figsize=(170 / 25.4, 70 / 25.4), dpi=300); FigureCanvasAgg(fig)
    ax = fig.add_axes([0.09, 0.2, 0.55, 0.72])
    ax.loglog(hs, e1, "o-", color="#c0141b", label="1 mm × 30 mm trace vs ρL/(wt)")
    ax.loglog(hs2, [max(e, 1e-3) for e in e2], "s-", color="#0b4fa8", label="annulus vs ln(b/a)/(2πσt)")
    ax.loglog([0.025, 0.4], [0.1, 1.6], "--", color="#888", lw=0.8, label="first-order slope")
    ax.set_xlabel("grid cell h [mm]", fontsize=8); ax.set_ylabel("|error| [%]", fontsize=8)
    ax.tick_params(labelsize=7); ax.grid(True, which="both", lw=0.3, color="#ddd"); ax.legend(fontsize=6.5, frameon=False)
    fig.text(0.68, 0.88, "Mesh convergence (pytest suite)", fontsize=8.5, fontweight="bold", va="top")
    txt = (f"Trace: R0 = {R0 * 1e3:.3f} mΩ\n" + "\n".join(f"  h={h:g} mm: {e:+.2f}%" for h, e in zip(hs, e1)) +
           f"\nAnnulus a=1, b=8 mm: R0 = {Ra * 1e3:.4f} mΩ\n" + "\n".join(f"  h={h:g} mm: {e:.2f}%" for h, e in zip(hs2, e2)) +
           "\nscikit-fem L-shape: within 3%\nσ0 = 5.8e7 S/m, T = 25 °C, 35 µm")
    fig.text(0.68, 0.80, txt, fontsize=6.8, va="top", family="DejaVu Sans Mono")
    fig.savefig(os.path.join(PR, "validation_convergence.png"), dpi=300, facecolor="white")
    print("validation", key["validation"])
with open(os.path.join(OUT, "key_numbers.json"), "w") as f:
    json.dump(key, f, indent=2, default=str)
