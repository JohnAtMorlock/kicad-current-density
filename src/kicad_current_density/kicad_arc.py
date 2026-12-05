"""Arc through three points -> polyline (shared by adapters)."""
import math


def arc3(s, m, e, max_err=0.005):
    ax, ay = s; bx, by = m; cx, cy = e
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return [s, e]
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    r = math.hypot(ax - ux, ay - uy)
    a0 = math.atan2(ay - uy, ax - ux); a1 = math.atan2(by - uy, bx - ux); a2 = math.atan2(cy - uy, cx - ux)
    tau = 2 * math.pi
    ccw = ((a1 - a0) % tau) < ((a2 - a0) % tau)
    span = ((a2 - a0) % tau) if ccw else -((a0 - a2) % tau)
    step = 2 * math.acos(max(1 - max_err / r, -1)) if r > max_err else 0.5
    n = max(2, int(math.ceil(abs(span) / max(step, 1e-3))) + 1)
    return [(ux + r * math.cos(a0 + span * k / (n - 1)), uy + r * math.sin(a0 + span * k / (n - 1))) for k in range(n)]
