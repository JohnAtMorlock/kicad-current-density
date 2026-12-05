"""Run the plugin on every test of the KCD test board, compare with hand calculations, render print figures.

usage: make_testboard_analysis.py OUTDIR [test,test,...]
writes OUTDIR/testboard_table.json|md, OUTDIR/reports/<test>_report.*, OUTDIR/print/tb_<test>_<q>_<layer>.png
"""
import json, math, os, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src")); sys.path.insert(0, os.path.dirname(__file__))
from kicad_current_density.loader import load
from kicad_current_density.contacts import parse_spec
from kicad_current_density.solver import solve, Settings
from kicad_current_density import report, physics
from make_testboard import TESTS

OUT = sys.argv[1]
only = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else None
PR = os.path.join(OUT, "print"); RP = os.path.join(OUT, "reports")
os.makedirs(PR, exist_ok=True); os.makedirs(RP, exist_ok=True)
BOARD = os.path.join(ROOT, "examples", "kcd_test_board", "kcd_test_board.kicad_pcb")
T_C = 25.0
rho = physics.rho_at(T_C); sigma = 1 / rho
tF, tIn, tB = 35e-6, 17.5e-6, 35e-6


def sq(rs):                 # list of (length_mm, width_mm) -> squares
    return sum(l / w for l, w in rs)


def via_R(L_mm, drill=0.3, plating_um=25):
    ro = drill / 2; ri = ro - plating_um / 1000
    return L_mm * 1e-3 / (sigma * math.pi * (ro ** 2 - ri ** 2) * 1e-6)


L_FB = 1.6 - 0.035 / 2 - 0.035 / 2            # F.Cu centre to B.Cu centre
L_FI1 = 0.035 / 2 + 0.2 + 0.0175 / 2           # F.Cu centre to In1.Cu centre
# hand calculation recipes: (R_hand [ohm], nominal J [A/mm2] (None = n/a), note)
def hand(name, I):
    s = rho / tF
    if name[0] == "S" and name[1].isdigit():
        w = float(name[1:]); return s * 38 / w, I / (w * 0.035), "rho*L/(w*t), L = 38 mm pad edge to pad edge"
    if name == "NECK":
        return s * ((16 + 16) / 2 + 4 / 0.5), I / (0.5 * 0.035), "32 mm at 2 mm + 4 mm at 0.5 mm"
    if name == "CORNER":
        return s * (36 / 2 + 0.56), I / (2 * 0.035), "36 mm at 2 mm + corner square counted as 0.56"
    if name == "STEP":
        return s * (27 / 3 + 9 / 1), I / (1 * 0.035), "27 mm at 3 mm + 9 mm at 1 mm"
    if name == "ZONE10":
        return s * 86 / 10, I / (10 * 0.035), "zone as a 10 mm wide trace, L = 86 mm"
    n = {"VIA1": 1, "VIA4": 4, "VIA25": 25, "VIA4B": 4}[name]
    if name == "VIA4B":
        rv = via_R(L_FI1); r = rho / tF * (14 + 14) / 5 + rho / tIn * 52 / 5 + 2 * rv / n
    else:
        rv = via_R(L_FB); r = rho / tF * (14 + 14) / 5 + rho / tB * 52 / 5 + 2 * rv / n
    return r, I / (5 * (0.0175 if name == "VIA4B" else 0.035)), f"F: 28 mm/5 mm sq + {'In1 17.5 um' if name == 'VIA4B' else 'B.Cu'} 52 mm/5 mm sq + 2 x R_via/{n}; R_via = {rv * 1e3:.3f} mOhm"

GRID = {"S0.25": 0.025, "S0.5": 0.05, "S1": 0.05, "S2": 0.1, "S5": 0.1, "NECK": 0.05, "CORNER": 0.1, "STEP": 0.05,
        "ZONE10": 0.1, "VIA1": 0.05, "VIA4": 0.05, "VIA25": 0.05, "VIA4B": 0.05}
snap, _ = load(BOARD)
rows = []
for name, net, ra, rb, I, desc in TESTS:
    if only and name not in only:
        continue
    cs = [parse_spec(snap, f"{ra}.1=+{I}", net), parse_spec(snap, f"{rb}.1=-{I}", net)]
    r = solve(snap, [net], cs, Settings(cell_mm=GRID[name]))
    report.write_report(r, os.path.join(RP, name + "_report"), cs, "kcd_test_board " + name)
    t = r.totals
    Rh, Jn, note = hand(name, I)
    row = {"test": name, "desc": desc, "net": net, "I_A": I, "cell_mm": GRID[name], "layers": r.layers,
           "R_plugin_mohm": t["r_eff_ohm"] * 1e3, "R_hand_mohm": Rh * 1e3,
           "R_diff_pct": (t["r_eff_ohm"] / Rh - 1) * 100,
           "dV_plugin_mV": t["delta_v"] * 1e3, "dV_hand_mV": Rh * I * 1e3,
           "P_mW": t["power_w"] * 1e3, "J_peak_A_mm2": t["j_peak_amm2"], "J_peak_layer": t.get("j_peak_layer"),
           "J_nominal_A_mm2": Jn, "crowding": (t["j_peak_amm2"] / Jn) if Jn else None, "hand_note": note,
           "unknowns": r.info["n_unknowns"], "solve_s": r.info["t_total_s"], "warnings": r.warnings}
    if name.startswith("VIA"):
        n = {"VIA1": 1, "VIA4": 4, "VIA25": 25, "VIA4B": 4}[name]
        imax = max(v.current for v in r.vias); rv = r.vias[0].resistance
        a = {"VIA1": 0.0, "VIA4": 1.5, "VIA25": 4.0, "VIA4B": 1.5}[name]
        tl = tIn if name == "VIA4B" else tB
        row["R_hand_refined_mohm"] = (Rh - (a / 15) * (rho / tF + rho / tl) * 1e3 / 1e3) * 1e3
        row["R_refined_diff_pct"] = (t["r_eff_ohm"] / (Rh - (a / 15) * (rho / tF + rho / tl)) - 1) * 100
        row.update({"n_vias_total": len(r.vias), "via_I_max_A": imax, "via_I_ideal_A": I / n,
                    "via_I_ratio": imax / (I / n), "via_R_barrel_mohm": rv * 1e3,
                    "via_R_barrel_hand_mohm": via_R(L_FI1 if name == "VIA4B" else L_FB) * 1e3,
                    "via_drop_plugin_mV": 2 * (I / n) * rv * 1e3,
                    "via_drop_hand_mV": 2 * (I / n) * via_R(L_FI1 if name == "VIA4B" else L_FB) * 1e3,
                    "via_drop_worst_end_mV": imax * rv * 1e3,
                    "via_J_max_A_mm2": imax / (math.pi * (0.15 ** 2 - 0.125 ** 2))})
    rows.append(row)
    print(name, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()
                 if k in ("R_plugin_mohm", "R_hand_mohm", "R_diff_pct", "J_peak_A_mm2", "J_nominal_A_mm2", "via_I_ratio", "solve_s")}, flush=True)
    lay = ["F.Cu"] + (["In1.Cu"] if name == "VIA4B" else ["B.Cu"] if name.startswith("VIA") else [])
    vy = {"VIA1": 62, "VIA4": 73.5, "VIA25": 85, "VIA4B": 96}.get(name)
    ZOOM = {"NECK": (66, 84, 2.5, 11.5), "STEP": (76, 92, 31.5, 38.5), "CORNER": (74, 90, 11, 25)}
    if vy:
        ZOOM[name] = (12, 38, vy - 6, vy + 6)
    for l in lay:
        for q, lg in (("j", True), ("drop", False)):
            if q == "drop" and l != "F.Cu":
                continue
            fn = os.path.join(PR, f"tb_{name}_{q}_{l.replace('.', '_')}.png")
            report.render_figure(r, l, q, fn, theme="light", log=lg and name not in ("S0.25", "S0.5", "S1", "S2", "S5", "ZONE10"),
                                 contacts=cs, board_name="kcd_test_board " + name, width_mm=170, dpi=300, fontsize=8, metadata=True)
        if name in ZOOM:
            fn = os.path.join(PR, f"tb_{name}_j_{l.replace('.', '_')}_zoom.png")
            report.render_figure(r, l, "j", fn, theme="light", log=False, contacts=cs, board_name="kcd_test_board " + name,
                                 width_mm=170, dpi=300, fontsize=8, metadata=True, crop=ZOOM[name])
    if name in ZOOM:
        fn = os.path.join(PR, f"tb_{name}_drop_F_Cu_zoom.png")
        report.render_figure(r, "F.Cu", "drop", fn, theme="light", log=False, contacts=cs, board_name="kcd_test_board " + name,
                             width_mm=170, dpi=300, fontsize=8, metadata=True, crop=ZOOM[name])
sweep = {}
if not only:
    for name, net, ra, rb, I, desc in TESTS:
        if name in ("NECK", "CORNER", "STEP"):
            cs = [parse_spec(snap, f"{ra}.1=+{I}", net), parse_spec(snap, f"{rb}.1=-{I}", net)]
            sweep[name] = {}
            for h in (0.2, 0.1, 0.05, 0.025):
                r = solve(snap, [net], cs, Settings(cell_mm=h))
                sweep[name][h] = {"J_peak": r.totals["j_peak_amm2"], "R_mohm": r.totals["r_eff_ohm"] * 1e3}
            print("sweep", name, sweep[name], flush=True)
    json.dump(sweep, open(os.path.join(OUT, "grid_sweep.json"), "w"), indent=2)
json.dump(rows, open(os.path.join(OUT, "testboard_table.json" if not only else "testboard_table_partial.json"), "w"), indent=2, default=str)
if not only:
    L = ["| Test | I (A) | R plugin (mΩ) | R hand (mΩ) | diff | ΔV plugin (mV) | peak J plugin (A/mm²) | nominal J (A/mm²) | peak/nominal |",
         "|---|---|---|---|---|---|---|---|---|"]
    for w in rows:
        L.append(f"| {w['test']} | {w['I_A']:g} | {w['R_plugin_mohm']:.3f} | {w['R_hand_mohm']:.3f} | {w['R_diff_pct']:+.1f} % | "
                 f"{w['dV_plugin_mV']:.2f} | {w['J_peak_A_mm2']:.0f} | " + (f"{w['J_nominal_A_mm2']:.0f}" if w['J_nominal_A_mm2'] else "n/a") +
                 " | " + (f"{w['crowding']:.2f}" if w['crowding'] else "n/a") + " |")
    L += ["", "| Via test | I (A) | N per end | I per via ideal (A) | I per via max (A) | max/ideal | barrel R plugin/hand (mΩ) | via drop plugin/hand (mV, both ends) | total R, refined hand (mΩ) / diff |",
          "|---|---|---|---|---|---|---|---|---|"]
    for w in rows:
        if "via_I_max_A" in w:
            L.append(f"| {w['test']} | {w['I_A']:g} | {w['n_vias_total'] // 2} | {w['via_I_ideal_A']:.3f} | {w['via_I_max_A']:.3f} | {w['via_I_ratio']:.2f} | "
                     f"{w['via_R_barrel_mohm']:.3f} / {w['via_R_barrel_hand_mohm']:.3f} | {w['via_drop_plugin_mV']:.2f} / {w['via_drop_hand_mV']:.2f} | "
                     f"{w['R_hand_refined_mohm']:.3f} / {w['R_refined_diff_pct']:+.1f} % |")
    open(os.path.join(OUT, "testboard_table.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))
