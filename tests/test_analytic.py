"""Analytic validation of the solver (these numbers are quoted in the README)."""
import math
import numpy as np
import pytest
from helpers import plate, end_contacts
from kicad_current_density import physics
from kicad_current_density.geometry import BoardSnapshot, Shape, Track, Via, Contact, Layer, rect_ring, circle_ring, default_layers
from kicad_current_density.solver import solve, Settings, SolveError

RHO25 = physics.rho_at(25.0)
T = 35e-6


@pytest.mark.parametrize("h,tol", [(0.25, 0.012), (0.1, 0.005), (0.05, 0.0025)])
def test_straight_trace_resistance(h, tol):
    # 1 mm x 30 mm, contacts cover 2 mm at each end -> 26 mm between equipotential contacts
    r = solve(plate(), ["N"], end_contacts(30, 1.0), Settings(cell_mm=h))
    R0 = RHO25 * 0.026 / (1e-3 * T)
    assert abs(r.totals["r_eff_ohm"] / R0 - 1) < tol
    assert r.totals["j_peak_amm2"] == pytest.approx(5 / (1 * 0.035), rel=1e-3)


def test_convergence_first_order():
    errs = []
    R0 = RHO25 * 0.026 / (1e-3 * T)
    for h in (0.2, 0.1, 0.05):
        r = solve(plate(), ["N"], end_contacts(30, 1.0), Settings(cell_mm=h))
        errs.append(abs(r.totals["r_eff_ohm"] - R0) / R0)
    assert errs[0] > errs[1] > errs[2]
    assert errs[1] / errs[2] > 1.6        # ~first order (contact edge position ~h/2)


def test_two_parallel_traces_half_resistance():
    b = BoardSnapshot("t", default_layers(2), nets=["N"], shapes=[
        Shape("F.Cu", "N", [[rect_ring(0, -2.5, 30, -1.5)]]), Shape("F.Cu", "N", [[rect_ring(0, 1.5, 30, 2.5)]])])
    cs = [Contact("A", 4, ["F.Cu"], polys={"F.Cu": [[rect_ring(-1, -3, 2, 3)]]}),
          Contact("B", -4, ["F.Cu"], polys={"F.Cu": [[rect_ring(28, -3, 31, 3)]]})]
    r = solve(b, ["N"], cs, Settings(cell_mm=0.05))
    R0 = RHO25 * 0.026 / (1e-3 * T) / 2
    assert abs(r.totals["r_eff_ohm"] / R0 - 1) < 0.01


def test_track_capsule_matches_polygon():
    b = BoardSnapshot("t", default_layers(2), nets=["N"], tracks=[Track("F.Cu", "N", 0, 0, 30, 0, 1.0)])
    r = solve(b, ["N"], end_contacts(30, 1.0), Settings(cell_mm=0.05))
    # rounded caps sit under the contacts, so R matches the rectangle case
    R0 = RHO25 * 0.026 / (1e-3 * T)
    assert abs(r.totals["r_eff_ohm"] / R0 - 1) < 0.01


def test_via_barrel_resistance():
    # pad on F.Cu and B.Cu joined only by one via; vary barrel R and check difference
    lay = [Layer("F.Cu", 0.035, 0.0175), Layer("B.Cu", 0.035, 1.5825)]
    b = BoardSnapshot("t", lay, nets=["N"], shapes=[Shape("F.Cu", "N", [[rect_ring(-2, -2, 2, 2)]]),
                                                     Shape("B.Cu", "N", [[rect_ring(-2, -2, 2, 2)]])],
                      vias=[Via(0, 0, 0.3, 0.6, ["F.Cu", "B.Cu"], "N")])
    cs = [Contact("A", 1, ["F.Cu"], polys={"F.Cu": [[rect_ring(-2.5, -2.5, 2.5, 2.5)]]}),
          Contact("B", -1, ["B.Cu"], polys={"B.Cu": [[rect_ring(-2.5, -2.5, 2.5, 2.5)]]})]
    r = solve(b, ["N"], cs, Settings(cell_mm=0.05, plating_um=25))
    ro, ri = 0.15e-3, 0.125e-3
    Rv = RHO25 * 1.565e-3 / (math.pi * (ro ** 2 - ri ** 2))
    assert r.vias[0].resistance == pytest.approx(Rv, rel=1e-9)
    assert r.totals["r_eff_ohm"] == pytest.approx(Rv, rel=0.03)    # pads are near-equipotential contacts
    assert r.vias[0].current == pytest.approx(1.0, rel=1e-6)


def test_filled_via_lower_resistance():
    lay = [Layer("F.Cu", 0.035, 0.0), Layer("B.Cu", 0.035, 1.6)]
    sh = [Shape("F.Cu", "N", [[rect_ring(-1, -1, 1, 1)]]), Shape("B.Cu", "N", [[rect_ring(-1, -1, 1, 1)]])]
    cs = [Contact("A", 1, ["F.Cu"], x=0, y=0, diameter=2), Contact("B", -1, ["B.Cu"], x=0, y=0, diameter=2)]
    r1 = solve(BoardSnapshot("t", lay, shapes=sh, vias=[Via(0, 0, 0.3, 0.6, ["F.Cu", "B.Cu"], "N")], nets=["N"]), ["N"], cs)
    r2 = solve(BoardSnapshot("t", lay, shapes=sh, vias=[Via(0, 0, 0.3, 0.6, ["F.Cu", "B.Cu"], "N", filled=True)], nets=["N"]), ["N"], cs)
    assert r2.vias[0].resistance < r1.vias[0].resistance / 3


def test_annular_spreading_resistance():
    """Disc contact radius a inside ring contact at radius b: R = ln(b/a) / (2 pi sigma t)."""
    a, b_ = 1.0, 8.0
    snap = BoardSnapshot("t", default_layers(2), nets=["N"], shapes=[Shape("F.Cu", "N", [[circle_ring(0, 0, b_ + 1.0, 256)]])])
    ring = [circle_ring(0, 0, b_ + 1.5, 256), circle_ring(0, 0, b_, 256)]
    cs = [Contact("in", 1, ["F.Cu"], x=0, y=0, diameter=2 * a), Contact("out", -1, ["F.Cu"], polys={"F.Cu": [ring]})]
    r = solve(snap, ["N"], cs, Settings(cell_mm=0.05))
    R0 = math.log(b_ / a) / (2 * math.pi * physics.sigma_at(25) * T)
    assert abs(r.totals["r_eff_ohm"] / R0 - 1) < 0.02


def test_current_and_energy_conservation():
    r = solve(plate(), ["N"], end_contacts(30, 1.0), Settings(cell_mm=0.1))
    assert r.info["energy_balance_err"] < 1e-6
    assert r.info["relative_residual"] < 1e-8
    assert r.totals["power_w"] == pytest.approx(r.totals["current_a"] ** 2 * r.totals["r_eff_ohm"], rel=1e-9)


def test_temperature_coefficient():
    r20 = solve(plate(), ["N"], end_contacts(30, 1.0), Settings(cell_mm=0.1, temperature_c=20))
    r100 = solve(plate(), ["N"], end_contacts(30, 1.0), Settings(cell_mm=0.1, temperature_c=100))
    assert r100.totals["r_eff_ohm"] / r20.totals["r_eff_ohm"] == pytest.approx(1 + 0.00393 * 80, rel=1e-6)
    with pytest.raises(ValueError):
        physics.sigma_at(150)


def test_thickness_override_and_oz():
    r1 = solve(plate(), ["N"], end_contacts(30, 1.0), Settings(cell_mm=0.1, default_copper_um=35))
    r2 = solve(plate(), ["N"], end_contacts(30, 1.0), Settings(cell_mm=0.1, default_copper_um=70))
    assert r1.totals["r_eff_ohm"] / r2.totals["r_eff_ohm"] == pytest.approx(2.0, rel=1e-6)
    assert physics.oz_to_um(2) == 70 and physics.um_to_oz(17.5) == 0.5


def test_independent_fem_check():
    """Compare against scikit-fem (P1 FEM on a triangle mesh) for an L-shaped conductor."""
    skfem = pytest.importorskip("skfem")
    from skfem import MeshTri, Basis, ElementTriP1, BilinearForm, condense, solve as fsolve
    from skfem.helpers import dot, grad
    # L-shape: [0,10]x[0,2] U [8,10]x[0,10]; contacts on the left edge (x=0) and top edge (y=10)
    m = MeshTri.init_lshaped().refined(6)          # [-1,1]^2 minus a quadrant -> use own geometry below
    m = MeshTri.init_tensor(np.linspace(0, 10, 201), np.linspace(0, 10, 201))
    keep = m.f2t  # unused
    cen = m.p[:, m.t].mean(axis=1)
    inside = (cen[1] <= 2.0) | (cen[0] >= 8.0)
    m = m.remove_elements(np.nonzero(~inside)[0])
    basis = Basis(m, ElementTriP1())

    @BilinearForm
    def lap(u, v, w):
        return dot(grad(u), grad(v))
    K = lap.assemble(basis)
    x = np.zeros(basis.N)
    left = np.nonzero(m.p[0] < 1e-9)[0]; top = np.nonzero(m.p[1] > 10 - 1e-9)[0]
    x[left] = 1.0
    D = np.concatenate([left, top])
    V = fsolve(*condense(K, np.zeros(basis.N), x=x, D=D))
    # current through left edge = sheet conductance * flux; squares = 1/flux for unit V
    flux = float(-(K @ V)[top].sum())
    n_squares_fem = 1.0 / flux
    # FV solver, equipotential contacts as thin strips just outside the copper
    snap = BoardSnapshot("t", default_layers(2), nets=["N"], shapes=[
        Shape("F.Cu", "N", [[[(0, 0), (10, 0), (10, 10), (8, 10), (8, 2), (0, 2)]]])])
    cs = [Contact("L", 1, ["F.Cu"], polys={"F.Cu": [[rect_ring(-1, -0.5, 0.025, 2.5)]]}),
          Contact("T", -1, ["F.Cu"], polys={"F.Cu": [[rect_ring(7.5, 9.975, 10.5, 11)]]})]
    r = solve(snap, ["N"], cs, Settings(cell_mm=0.05, margin_mm=1.5))
    n_squares_fv = r.totals["r_eff_ohm"] * physics.sigma_at(25) * T
    assert abs(n_squares_fv / n_squares_fem - 1) < 0.03, (n_squares_fv, n_squares_fem)
