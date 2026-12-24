"""One self-contained HTML results report (inline CSS, base64 PNG maps, no external assets) and an optional PDF of
the maps."""
from __future__ import annotations

import base64
import datetime as _dt
import html
import io
import os
from typing import Optional, Sequence

import numpy as np

from . import __version__, ipc2152, physics, power, report

CSS = """
body{font-family:Segoe UI,Helvetica,Arial,sans-serif;margin:24px auto;max-width:1000px;color:#1b1f23;line-height:1.4}
h1{font-size:22px;margin-bottom:2px}h2{font-size:16px;margin-top:26px;border-bottom:2px solid #e07b39;padding-bottom:3px}
table{border-collapse:collapse;margin:6px 0;font-size:13px}th,td{border:1px solid #c9ced4;padding:3px 8px;text-align:right}
th{background:#f0f2f4}td.l,th.l{text-align:left}.kv td:first-child{text-align:left;color:#444}
.note{color:#555;font-size:12px}.warn{background:#fff4d6;border-left:4px solid #e0a800;padding:6px 10px;margin:6px 0}
.danger{background:#ffe0dd;border-left:4px solid #d9381e;padding:6px 10px;margin:6px 0}
.est{background:#eef3fb;border-left:4px solid #3b6fb6;padding:6px 10px;margin:6px 0;font-size:13px}
img{max-width:100%;border:1px solid #c9ced4;margin:6px 0}.mono{font-family:Consolas,monospace;font-size:12px}
"""


def _e(x) -> str:
    return html.escape(str(x))


def _png_b64(result, layer, q, contacts, probes, board_name, theme="light", palette=None, width_mm=170, dpi=150,
             view=None) -> str:
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".png"); os.close(fd)
    try:
        # the HTML page is white: plots keep the print (light) background; scale, palette and toggles follow the view
        report.render_figure(result, layer, q, tmp, theme=theme, palette=palette or report.PALETTES[4], view=view,
                             contacts=contacts, probes=[p for p in probes if p["layer"] == layer],
                             board_name=board_name, width_mm=width_mm, dpi=dpi)
        with open(tmp, "rb") as f:
            return base64.b64encode(f.read()).decode()
    finally:
        os.remove(tmp)


def _table(headers, rows, left_cols=()):
    h = "".join(f"<th class='{'l' if i in left_cols else ''}'>{_e(x)}</th>" for i, x in enumerate(headers))
    b = "".join("<tr>" + "".join(f"<td class='{'l' if i in left_cols else ''}'>{_e(c)}</td>" for i, c in enumerate(r))
                + "</tr>" for r in rows)
    return f"<table><tr>{h}</tr>{b}</table>"


def build_html(result, snap, contacts: Sequence = (), probes: Sequence = (), board_name: str = "",
               target_dt_c: float = 10.0, layers: Optional[Sequence[str]] = None, balance_note: str = "",
               maps=("j", "drop", "pmm"), view=None) -> str:
    """``view`` (a ``report.ViewState``): the plots use the viewer's scale (linear / log), palette, map type, layer
    and overlay toggles. The viewed map and layer come first; without a view the defaults are used."""
    t = result.totals
    st = result.settings
    rd = report.report_dict(result, contacts, board_name)
    name = board_name or snap.name
    P = []
    P.append(f"<!doctype html><html><head><meta charset='utf-8'><title>Current density report – {_e(name)}</title>"
             f"<style>{CSS}</style></head><body>")
    P.append(f"<h1>Current density report</h1><div class='note'>{_e(name)} · net(s) {_e(', '.join(result.nets))} · "
             f"generated {_dt.datetime.now().isoformat(timespec='minutes')} · KiCad Current Density {__version__}</div>")
    for w in result.warnings:
        cls = "danger" if w.startswith("DANGER") else "warn"
        P.append(f"<div class='{cls}'>{_e(w)}</div>")

    P.append("<h2>Result</h2>")
    P.append("<table class='kv'>" + "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in [
        ("Total current", f"{t['current_a']:.4g} A"),
        ("Voltage drop ΔV (source – sink)", f"{t['delta_v'] * 1e3:.4g} mV"),
        ("Resistance R = ΔV / I", f"{t['r_eff_ohm'] * 1e3:.5g} mΩ"),
        ("Power P", f"{t['power_w'] * 1e3:.4g} mW"),
        (f"Disc-averaged |J| ({t.get('j_disc_radius_mm', st.j_avg_disc_mm):g} mm radius, warning metric, "
         f"grid h = {result.grid.h:g} mm)", f"{t.get('j_disc_amm2', float('nan')):.4g} A/mm² "
         f"({t.get('j_disc_layer', '')})"),
        (f"99th-percentile |J| (grid h = {result.grid.h:g} mm)", f"{t.get('j_p99_amm2', float('nan')):.4g} A/mm²"),
        ("Raw peak |J| (mesh-dependent, excludes contact cells)", f"{t['j_peak_amm2']:.4g} A/mm² "
         f"({t.get('j_peak_layer', '')})"),
        ("Peak current per width K", f"{t['k_peak_amm']:.4g} A/mm"),
    ]) + "</table>")

    P.append("<h2>Sources and sinks</h2>")
    rows = [[c.name, f"{c.current:+.4g}", "/".join(c.layers), "pad copper" if c.polys else f"Ø {c.diameter:g} mm",
             c.mode, "locked" if getattr(c, "locked", False) else ""] for c in contacts]
    volt = {c.name: c.voltage * 1e3 for c in result.contacts}
    for r_, c in zip(rows, contacts):
        r_.append(f"{volt.get(c.name, float('nan')):.4g}")
    P.append(_table(["Contact", "Current A", "Layers", "Shape", "Mode", "Lock", "Voltage mV"], rows, (0, 2, 3, 4, 5)))
    if balance_note:
        P.append(f"<div class='note'>{_e(balance_note)}</div>")

    P.append("<h2>Copper (from the board stackup) and settings</h2>")
    P.append(_table(["Layer", "Thickness µm", "oz", "Source"],
                    [[ln, f"{result.thickness_mm[ln] * 1e3:.4g}", f"{physics.um_to_oz(result.thickness_mm[ln] * 1e3):.2f}",
                      result.thickness_source.get(ln, "stackup")] for ln in result.layers], (0, 3)))
    P.append("<table class='kv'>" + "".join(f"<tr><td>{k}</td><td>{_e(v)}</td></tr>" for k, v in [
        ("Grid cell h", f"{result.grid.h:g} mm ({result.grid.nx} × {result.grid.ny} cells, supersample {st.supersample})"),
        ("Temperature", f"{st.temperature_c:g} °C (copper resistivity from the temperature coefficient)"),
        ("Via plating", f"{st.plating_um:g} µm – {result.plating_source}"),
        ("Contact model / link", f"contact_link {st.contact_link:g}, via_link {st.via_link:g}"),
        ("Balance", st.balance),
        ("Solver", f"{result.info.get('method')}, {result.info.get('n_unknowns', 0):,} unknowns, residual "
                   f"{result.info.get('relative_residual', 0):.2e}, energy-balance error "
                   f"{result.info.get('energy_balance_err', 0):.2e}"),
    ]) + "</table>")
    vd = result.board_meta.get("via_defs")
    if vd:
        from . import projectinfo
        import json
        P.append("<div class='note'>" + "<br>".join(_e(x) for x in projectinfo.describe(json.loads(vd), result.vias))
                 + "</div>")

    P.append("<h2>Power dissipation (I²R)</h2>")
    pt = power.power_table(result)
    P.append(_table(["Layer", "Cu µm", "P mW", "Share"],
                    [[r["layer"], f"{r['thickness_um']:.3g}", f"{r['power_w'] * 1e3:.4g}", f"{r['share'] * 100:.1f} %"]
                     for r in pt["layers"]] +
                    [["Copper layers", "", f"{pt['planes_w'] * 1e3:.4g}", ""],
                     [f"Vias / barrels ({pt['n_vias']})", "", f"{pt['vias_w'] * 1e3:.4g}", ""],
                     ["Links", "", f"{pt['links_w'] * 1e3:.4g}", ""],
                     ["Total", "", f"{pt['total_w'] * 1e3:.4g}", ""]], (0,)))
    P.append(f"<div class='note'>Check: I·ΔV = {pt['current_a']:.4g} A × {pt['delta_v_v'] * 1e3:.4g} mV = "
             f"{pt['iv_w'] * 1e3:.4g} mW (difference {pt['rel_err'] * 100:.2g} %).</div>")
    vr = power.via_rows(result, 15)
    if vr:
        P.append(_table(["x, y mm", "Kind", "Ref", "Layers", "I A", "R mΩ", "P mW", "Fill", "Barrel area mm²",
                         "Barrel J A/mm²", "Barrel ΔT °C"],
                        [[f"{v['x']:.2f}, {v['y']:.2f}", v["kind"], v["ref"], v["layers"], f"{v['current_a']:.3g}",
                          f"{v['r_mohm']:.3g}", f"{v['power_mw']:.3g}", "filled" if v["filled"] else "plated",
                          f"{v['barrel_area_mm2']:.3g}", f"{v['j_barrel_amm2']:.3g}", f"{v['dt_c']:.3g}"]
                         for v in vr], (0, 1, 2, 3, 7)))
        P.append(f"<div class='note'>{_e(power.VIA_BARREL_NOTE)}.</div>")

    P.append("<h2>Temperature rise – IPC-2152 chart estimate</h2>")
    ests = ipc2152.estimates(result, snap, result.nets, target_dt_c)
    P.append(f"<div class='est'><b>{_e(ipc2152.LABEL)}</b><br>Fit: {_e(ipc2152.SOURCE)}.<br>"
             f"Flag window (this tool's own; the source states none): ΔT {ipc2152.RANGE_DT_C[0]:g}–{ipc2152.RANGE_DT_C[1]:g} °C, "
             f"width {ipc2152.RANGE_WIDTH_MIL[0]:g}–{ipc2152.RANGE_WIDTH_MIL[1]:g} mil, copper "
             f"{ipc2152.RANGE_THICKNESS_MIL[0]:g}–{ipc2152.RANGE_THICKNESS_MIL[1]:g} mil, board "
             f"{ipc2152.RANGE_BOARD_MM[0]:g}–{ipc2152.RANGE_BOARD_MM[1]:g} mm. External vs internal chosen by layer. "
             "No board-thickness, plane, adjacent-trace or altitude modifier is applied.<br>"
             f"{_e(ipc2152.NO_PLANE_NOTE)}</div>")
    s = ipc2152.summary(ests, target_dt_c)
    cw = ipc2152.ceiling_warning(ests)
    if cw:
        P.append(f"<div class='danger'>{_e(cw)}</div>")
    if s:
        w = s["worst"]
        P.append(f"<p>Worst segment: <b>{_e(w.layer)}</b> ({'internal' if w.internal else 'external'}), width "
                 f"{w.width_mm:.3g} mm ({w.width_mil:.4g} mil), carrying {w.current_a:.4g} A → "
                 f"<b>ΔT ≈ {w.dt_c:.3g} °C</b>. For ΔT = {target_dt_c:g} °C this path could carry about "
                 f"<b>{t['current_a'] * s['scale']:.4g} A</b> in total.</p>")
        fl = sorted({f for e in ests for f in e.flags
                     if not f.startswith("internal layer:") and not f.startswith("> ")})
        if fl:
            P.append("<div class='warn'>Outside the fit range: " + _e("; ".join(fl)) + "</div>")
        P.append(_table(["Layer", "Type", "Width mm", "I A", "ΔT °C", "T = ambient + ΔT, °C",
                         f"I at ΔT={target_dt_c:g} °C, A", "Segment", "Flag"],
                        [[e.layer, "int (no-plane baseline)" if e.internal else "ext", f"{e.width_mm:.3g}",
                          f"{e.current_a:.3g}", f"{e.dt_c:.3g}", f"{e.ambient_c + e.dt_c:.3g}", f"{e.imax_a:.3g}",
                          f"({e.x1:.1f},{e.y1:.1f})→({e.x2:.1f},{e.y2:.1f})",
                          "; ".join(e.flags)] for e in ests[:20]], (0, 1, 7, 8)))
    else:
        P.append("<p>No trace segments carry current on these net(s) (copper pours and pads are not covered by the "
                 "chart; use |J| and ΔV).</p>")

    P.append("<h2>Maps</h2>")
    if view is not None:
        P.append(f"<div class='note'>Plots follow the viewer: {_e(view.describe())}"
                 f"{', flow arrows' if view.arrows else ''}{', vias' if view.vias else ''}.</div>")
        maps = (view.q,) + tuple(m for m in maps if m != view.q)
    lays = list(layers) if layers else [ln for ln in result.layers
                                        if np.isfinite(result.j_amm2[ln]).any() and np.nanmax(result.p_wmm2[ln]) > 1e-9 *
                                        max(np.nanmax(result.p_wmm2[l2]) for l2 in result.layers)]
    if view is not None and view.layer in lays:
        lays = [view.layer] + [ln for ln in lays if ln != view.layer]
    for ln in lays:
        for q in maps:
            b = _png_b64(result, ln, q, contacts, probes, name, view=view)
            P.append(f"<img alt='{_e(report.QUANTITIES[q][0])} {_e(ln)}' src='data:image/png;base64,{b}'>")

    P.append("<h2>Probes</h2>")
    if probes:
        rows = []
        for k, p in enumerate(probes):
            r = result.value_at(p["layer"], p["x"], p["y"])
            rows.append([f"P{k + 1}", p["layer"], f"{p['x']:.2f}, {p['y']:.2f}",
                         f"{r.get('j', float('nan')):.4g}", f"{r.get('drop_mv', float('nan')):.4g}",
                         f"{r.get('p', float('nan')):.4g}"])
        P.append(_table(["#", "Layer", "x, y mm", "|J| A/mm²", "V mV (rel. sink)", "P W/mm²"], rows, (0, 1, 2)))
    else:
        P.append("<p class='note'>No probes pinned.</p>")
    P.append("<h2>Notes</h2><p class='note'>Model assumptions and limits are described in the plugin's Documentation. "
             "|J| near sharp corners and contact edges is mesh-dependent; the warning metric is the disc average. "
             "The IPC-2152 section is a chart estimate, not a thermal simulation.</p></body></html>")
    return "\n".join(P)


def write_html(path: str, result, snap, contacts=(), probes=(), board_name="", **kw) -> str:
    s = build_html(result, snap, contacts, probes, board_name, **kw)
    with open(path, "w", encoding="utf-8") as f:
        f.write(s)
    return path


def write_pdf_maps(path: str, result, contacts=(), probes=(), board_name="", layers=None, maps=("j", "drop", "pmm"),
                   view=None):
    """Simple multi-page PDF of the maps (matplotlib PdfPages); ``view`` as for :func:`build_html`."""
    from matplotlib.backends.backend_pdf import PdfPages
    lays = list(layers) if layers else list(result.layers)
    if view is not None:
        maps = (view.q,) + tuple(m for m in maps if m != view.q)
        if view.layer in lays:
            lays = [view.layer] + [ln for ln in lays if ln != view.layer]
    with PdfPages(path) as pdf:
        for ln in lays:
            for q in maps:
                fig = report.render_figure(result, ln, q, None, theme="light", palette=report.PALETTES[4], view=view,
                                           contacts=contacts, probes=[p for p in probes if p["layer"] == ln],
                                           board_name=board_name, dpi=150)
                pdf.savefig(fig)
    return path
