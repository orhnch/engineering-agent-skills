"""Independent hand checks for structural analysis results.

Pure Python 3.8+, no dependencies. Every value is converted to kN and m on input,
so a number with the wrong unit is an error instead of a silent factor of 1000.

    python check.py section i --h 300mm --b 150mm --tw 7.1mm --tf 10.7mm --r 15mm
    python check.py beam --spans 10 --supports pin,roller --udl 20kN/m --E 210GPa --I 8356cm4
    python check.py equilibrium joint_reactions.csv --expect DEAD:F3=94.2 --expect EQX:F1=-20
    python check.py compare 0.4277 0.4278 --name "tip deflection"

Output is JSON on stdout. Exit code 1 means a check failed or the input is invalid.
"""
import argparse
import csv
import json
import math
import re
import sys
from collections import OrderedDict

# --------------------------------------------------------------------------- units

# Every quantity is stored in kN and m. A bare number is taken as already in kN, m.
UNITS = {
    "length": {"m": 1.0, "cm": 1e-2, "mm": 1e-3},
    "force": {"kn": 1.0, "n": 1e-3, "mn": 1e3},
    "line": {"kn/m": 1.0, "n/mm": 1.0, "n/m": 1e-3, "kn/mm": 1e3},
    "area": {"m2": 1.0, "cm2": 1e-4, "mm2": 1e-6},
    "inertia": {"m4": 1.0, "cm4": 1e-8, "mm4": 1e-12},
    "stress": {"kn/m2": 1.0, "kpa": 1.0, "mpa": 1e3, "n/mm2": 1e3, "gpa": 1e6},
}
_NUM = re.compile(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([A-Za-z/0-9²⁴]*)\s*$")


class InputError(ValueError):
    pass


def parse(text, kind):
    """'8356cm4' -> 8.356e-05 (m4). Raises InputError on an unknown or wrong-kind unit."""
    m = _NUM.match(str(text))
    if not m:
        raise InputError(f"cannot read {text!r} as a number with a {kind} unit")
    value, unit = float(m.group(1)), m.group(2).lower().replace("²", "2").replace("⁴", "4")
    if not unit:
        return value
    table = UNITS[kind]
    if unit not in table:
        for other, units in UNITS.items():
            if unit in units:
                raise InputError(f"{text!r} has a unit of {other}, but {kind} was expected")
        raise InputError(f"unknown unit {unit!r} in {text!r}; use one of {sorted(table)}")
    return value * table[unit]


def r(x, digits=6):
    """Round to significant digits for readable JSON."""
    if x == 0 or not math.isfinite(x):
        return x
    return round(x, digits - 1 - int(math.floor(math.log10(abs(x)))))


# --------------------------------------------------------------------------- sections

STEEL_WEIGHT = 78.5  # kN/m3


def _integrate(width, lo, hi, n=20000):
    """Midpoint rule over a symmetric section: returns A, first moment of half, second moment."""
    dy = (hi - lo) / n
    A = S = I = 0.0
    for k in range(n):
        y = lo + (k + 0.5) * dy
        w = width(y) * dy
        A += w
        I += w * y * y
        if y > 0:
            S += w * y
    return A, S, I


def section_i(h, b, tw, tf, rr=0.0):
    """Doubly symmetric rolled I/H section with root radius rr (numerical integration)."""
    if not (0 < tw < b and 0 < 2 * tf < h and rr >= 0 and 2 * rr + tw <= b):
        raise InputError("I-section dimensions are inconsistent")
    inner = h / 2 - tf

    def width_y(y):                       # width at height y (bending about the strong axis)
        y = abs(y)
        if y > inner:
            return b
        d = inner - y
        return tw + (2 * (rr - math.sqrt(rr * rr - (rr - d) ** 2)) if d < rr else 0.0)

    def height_z(z):                      # material height at offset z (bending about the weak axis)
        z = abs(z)
        if z > b / 2:
            return 0.0
        if z <= tw / 2:
            return h
        e = z - tw / 2
        return 2 * tf + (2 * (rr - math.sqrt(rr * rr - (rr - e) ** 2)) if e < rr else 0.0)

    A, Sy, Iy = _integrate(width_y, -h / 2, h / 2)
    _, Sz, Iz = _integrate(height_z, -b / 2, b / 2)
    hw = h - 2 * tf
    av = max(A - 2 * b * tf + (tw + 2 * rr) * tf, hw * tw)   # EN 1993-1-1 6.2.6(3)a, eta = 1
    return _section_out("I", A, Iy, Iz, h, b, 2 * Sy, 2 * Sz, av,
                        "Av: EN 1993-1-1 6.2.6(3)a for load parallel to the web, eta = 1")


def section_rect(h, b):
    A = b * h
    return _section_out("rectangle", A, b * h ** 3 / 12, h * b ** 3 / 12, h, b,
                        b * h * h / 4, h * b * b / 4, 5 / 6 * A, "Av = 5/6 A")


def section_chs(d, t):
    if not 0 < 2 * t < d:
        raise InputError("CHS needs 0 < 2t < d")
    di = d - 2 * t
    A = math.pi / 4 * (d * d - di * di)
    I = math.pi / 64 * (d ** 4 - di ** 4)
    W = (d ** 3 - di ** 3) / 6
    return _section_out("CHS", A, I, I, d, d, W, W, 2 * A / math.pi, "Av = 2A/pi")


def section_rhs(h, b, t):
    if not (0 < 2 * t < h and 2 * t < b):
        raise InputError("RHS needs 0 < 2t < h and b")
    hi, bi = h - 2 * t, b - 2 * t
    A = b * h - bi * hi
    Iy = (b * h ** 3 - bi * hi ** 3) / 12
    Iz = (h * b ** 3 - hi * bi ** 3) / 12
    Wy = (b * h * h - bi * hi * hi) / 4
    Wz = (h * b * b - hi * bi * bi) / 4
    return _section_out("RHS", A, Iy, Iz, h, b, Wy, Wz, A * h / (b + h),
                        "sharp corners: catalogue values with corner radii are a few % lower; Av = A h/(b+h)")


def _section_out(kind, A, Iy, Iz, h, b, Wply, Wplz, Av, note):
    return OrderedDict([
        ("section", kind),
        ("units", "cm, cm2, cm3, cm4; weight kN/m for steel 78.5 kN/m3"),
        ("A_cm2", r(A * 1e4)),
        ("Iy_cm4", r(Iy * 1e8)), ("Iz_cm4", r(Iz * 1e8)),
        ("Wel_y_cm3", r(Iy / (h / 2) * 1e6)), ("Wel_z_cm3", r(Iz / (b / 2) * 1e6)),
        ("Wpl_y_cm3", r(Wply * 1e6)), ("Wpl_z_cm3", r(Wplz * 1e6)),
        ("Av_cm2", r(Av * 1e4)),
        ("iy_cm", r(math.sqrt(Iy / A) * 100)), ("iz_cm", r(math.sqrt(Iz / A) * 100)),
        ("Iy_over_Iz", r(Iy / Iz, 4)),
        ("steel_weight_kN_m", r(A * STEEL_WEIGHT, 4)),
        ("note", note),
    ])


# --------------------------------------------------------------------------- beam

SUPPORTS = {"pin": (True, False), "roller": (True, False), "fixed": (True, True), "free": (False, False)}


def _element_k(EI, L, phi):
    c = EI / (L ** 3 * (1 + phi))
    return [[12 * c, 6 * L * c, -12 * c, 6 * L * c],
            [6 * L * c, (4 + phi) * L * L * c, -6 * L * c, (2 - phi) * L * L * c],
            [-12 * c, -6 * L * c, 12 * c, -6 * L * c],
            [6 * L * c, (2 - phi) * L * L * c, -6 * L * c, (4 + phi) * L * L * c]]


def _solve_banded(K, F):
    """Gaussian elimination without pivoting, limited to the band (K is SPD for a stable beam)."""
    n = len(F)
    bw = max((j - i for i in range(n) for j in range(i, n) if K[i][j] != 0.0), default=0)
    K = [row[:] for row in K]
    F = F[:]
    for k in range(n):
        p = K[k][k]
        if abs(p) < 1e-12 * max(1.0, max(abs(K[i][i]) for i in range(n))):
            raise InputError("the beam is a mechanism: add supports or fix a support")
        for i in range(k + 1, min(n, k + bw + 1)):
            f = K[i][k] / p
            if f == 0.0:
                continue
            for j in range(k, min(n, k + bw + 1)):
                K[i][j] -= f * K[k][j]
            F[i] -= f * F[k]
    u = [0.0] * n
    for i in range(n - 1, -1, -1):
        s = F[i] - sum(K[i][j] * u[j] for j in range(i + 1, min(n, i + bw + 1)))
        u[i] = s / K[i][i]
    return u


def beam(spans, supports, EI, udls=(), points=(), GAv=None, n_elements=400):
    """Continuous beam, vertical loads. Loads positive downward. Returns a result dict.

    spans: lengths [m]; supports: one name per span boundary (len(spans)+1) from SUPPORTS;
    udls: (w [kN/m], a, b) with a, b positions from the left end; points: (P [kN], x).
    GAv: shear stiffness G*Av [kN] for Timoshenko beam elements, None for bending only.
    """
    if len(supports) != len(spans) + 1:
        raise InputError(f"{len(spans)} span(s) need {len(spans) + 1} supports, got {len(supports)}")
    for s in supports:
        if s not in SUPPORTS:
            raise InputError(f"support {s!r} is not one of {sorted(SUPPORTS)}")
    L_tot = sum(spans)
    sup_x = [0.0]
    for s in spans:
        sup_x.append(sup_x[-1] + s)
    for w, a, b in udls:
        if not (0 <= a < b <= L_tot + 1e-9):
            raise InputError(f"UDL range {a}-{b} m is outside the beam (0-{L_tot} m)")
    for P, x in points:
        if not (0 <= x <= L_tot + 1e-9):
            raise InputError(f"point load at {x} m is outside the beam (0-{L_tot} m)")

    keys = sorted(set([round(x, 12) for x in sup_x] + [round(x, 12) for _, x in points]
                      + [round(v, 12) for _, a, b in udls for v in (a, b)]))
    nodes = []
    for x0, x1 in zip(keys, keys[1:]):
        m = max(1, int(math.ceil((x1 - x0) / L_tot * n_elements)))
        nodes.extend(x0 + (x1 - x0) * k / m for k in range(m))
    nodes.append(keys[-1])
    nn = len(nodes)
    ndof = 2 * nn
    K = [[0.0] * ndof for _ in range(ndof)]
    F = [0.0] * ndof
    elem_w = []
    for e in range(nn - 1):
        L = nodes[e + 1] - nodes[e]
        phi = 0.0 if GAv is None else 12 * EI / (GAv * L * L)
        ke = _element_k(EI, L, phi)
        dofs = [2 * e, 2 * e + 1, 2 * e + 2, 2 * e + 3]
        for i in range(4):
            for j in range(4):
                K[dofs[i]][dofs[j]] += ke[i][j]
        xm = (nodes[e] + nodes[e + 1]) / 2
        w = sum(wi for wi, a, b in udls if a <= xm <= b)
        elem_w.append(w)
        if w:
            F[2 * e] -= w * L / 2
            F[2 * e + 1] -= w * L * L / 12
            F[2 * e + 2] -= w * L / 2
            F[2 * e + 3] += w * L * L / 12

    def node_at(x):
        return min(range(nn), key=lambda i: abs(nodes[i] - x))

    for P, x in points:
        F[2 * node_at(x)] -= P
    fixed = set()
    for name, x in zip(supports, sup_x):
        i = node_at(x)
        tv, tr = SUPPORTS[name]
        if tv:
            fixed.add(2 * i)
        if tr:
            fixed.add(2 * i + 1)
    free = [d for d in range(ndof) if d not in fixed]
    if not fixed:
        raise InputError("the beam has no supports")
    uf = _solve_banded([[K[i][j] for j in free] for i in free], [F[i] for i in free])
    u = [0.0] * ndof
    for d, val in zip(free, uf):
        u[d] = val

    reactions = []
    for name, x in zip(supports, sup_x):
        i = node_at(x)
        rv = sum(K[2 * i][j] * u[j] for j in range(ndof)) - F[2 * i] if SUPPORTS[name][0] else 0.0
        rm = sum(K[2 * i + 1][j] * u[j] for j in range(ndof)) - F[2 * i + 1] if SUPPORTS[name][1] else 0.0
        reactions.append((name, x, rv, rm))

    # Internal forces by statics from the left: upward forces positive, sagging moment positive.
    def forces_at(x, side):
        """side=-1: just left of x, +1: just right of x."""
        V = M = 0.0
        eps = 1e-9 * L_tot
        for _, xr, rv, rm in reactions:
            if xr < x - eps or (abs(xr - x) <= eps and side > 0):
                V += rv
                M += rv * (x - xr) - rm
        for P, xp in points:
            if xp < x - eps or (abs(xp - x) <= eps and side > 0):
                V -= P
                M -= P * (x - xp)
        for w, a, b in udls:
            c = min(x, b) - a
            if c > 0:
                V -= w * c
                M -= w * c * (x - a - c / 2)
        return V, M

    samples = []
    for i, x in enumerate(nodes):
        for side in (-1, 1):
            V, M = forces_at(x, side)
            samples.append((x, V, M))
        if i < nn - 1 and elem_w[i]:          # moment peak inside a loaded element (V = 0)
            V0, _ = forces_at(x, 1)
            x0 = x + V0 / elem_w[i]
            if x < x0 < nodes[i + 1]:
                samples.append((x0,) + forces_at(x0, 1))
    m_pos = max(samples, key=lambda s: s[2])
    m_neg = min(samples, key=lambda s: s[2])
    v_abs = max(samples, key=lambda s: abs(s[1]))
    v = [u[2 * i] for i in range(nn)]
    i_dn = min(range(nn), key=lambda i: v[i])
    i_up = max(range(nn), key=lambda i: v[i])

    span_checks = []
    for k, Ls in enumerate(spans):
        idx = [i for i in range(nn) if sup_x[k] - 1e-9 <= nodes[i] <= sup_x[k + 1] + 1e-9]
        d = max(-v[i] for i in idx)
        span_checks.append(OrderedDict([("span", k + 1), ("L_m", r(Ls)), ("max_down_mm", r(d * 1e3)),
                                        ("L_over_deflection", r(Ls / d, 4) if d > 1e-15 else None)]))
    total_load = sum(P for P, _ in points) + sum(w * (b - a) for w, a, b in udls)
    out = OrderedDict([
        ("units", "kN, m; deflection in mm; loads positive downward; sagging moment positive"),
        ("model", "Timoshenko (bending + shear)" if GAv else "Euler-Bernoulli (bending only)"),
        ("reactions", [OrderedDict([("x_m", r(x)), ("support", n), ("V_kN", r(rv)), ("M_kNm", r(rm))])
                       for n, x, rv, rm in reactions]),
        ("total_load_kN", r(total_load)),
        ("sum_reactions_kN", r(sum(rv for _, _, rv, _ in reactions))),
        ("M_max_sagging", OrderedDict([("kNm", r(m_pos[2])), ("x_m", r(m_pos[0], 4))])),
        ("M_max_hogging", OrderedDict([("kNm", r(m_neg[2])), ("x_m", r(m_neg[0], 4))])),
        ("V_max_abs", OrderedDict([("kN", r(abs(v_abs[1]))), ("x_m", r(v_abs[0], 4))])),
        ("deflection_max_down", OrderedDict([("mm", r(-v[i_dn] * 1e3)), ("x_m", r(nodes[i_dn], 4))])),
        ("deflection_max_up", OrderedDict([("mm", r(v[i_up] * 1e3)), ("x_m", r(nodes[i_up], 4))])),
        ("spans", span_checks),
    ])
    cf = closed_form(spans, supports, EI, udls, points)
    if cf:
        out["closed_form"] = cf
    return out


PROPPED = (39 + 55 * math.sqrt(33)) / 65536   # max deflection coefficient, = 1/184.6


def closed_form(spans, supports, EI, udls, points):
    """Textbook values for single-span standard cases (bending only), as a cross-check."""
    if len(spans) != 1:
        return None
    L = spans[0]
    s = tuple("pin" if x == "roller" else x for x in supports)
    full_udl = len(udls) == 1 and not points and udls[0][1] == 0 and abs(udls[0][2] - L) < 1e-9
    one_point = len(points) == 1 and not udls
    if full_udl:
        w = udls[0][0]
        cases = {
            ("pin", "pin"): ("simply supported, full UDL", w * L * L / 8, 0.0, 5 * w * L ** 4 / (384 * EI)),
            ("fixed", "free"): ("cantilever, full UDL", 0.0, -w * L * L / 2, w * L ** 4 / (8 * EI)),
            ("free", "fixed"): ("cantilever, full UDL", 0.0, -w * L * L / 2, w * L ** 4 / (8 * EI)),
            ("fixed", "fixed"): ("fixed-fixed, full UDL", w * L * L / 24, -w * L * L / 12, w * L ** 4 / (384 * EI)),
            ("fixed", "pin"): ("propped cantilever, full UDL", 9 * w * L * L / 128, -w * L * L / 8,
                               PROPPED * w * L ** 4 / EI),
            ("pin", "fixed"): ("propped cantilever, full UDL", 9 * w * L * L / 128, -w * L * L / 8,
                               PROPPED * w * L ** 4 / EI),
        }
    elif one_point:
        P, x = points[0]
        a, b = x, L - x
        cases = {}
        if s == ("pin", "pin") and 0 < x < L:
            bs = min(a, b)
            cases[s] = ("simply supported, point load", P * a * b / L, 0.0,
                        P * bs * (L * L - bs * bs) ** 1.5 / (9 * math.sqrt(3) * L * EI))
        if (s == ("fixed", "free") and abs(x - L) < 1e-9) or (s == ("free", "fixed") and x < 1e-9):
            cases[s] = ("cantilever, tip point load", 0.0, -P * L, P * L ** 3 / (3 * EI))
    else:
        return None
    if s not in cases:
        return None
    name, msag, mhog, d = cases[s]
    return OrderedDict([("case", name), ("M_sagging_kNm", r(msag)), ("M_hogging_kNm", r(mhog)),
                        ("deflection_mm", r(d * 1e3)),
                        ("note", "bending only (Euler-Bernoulli)")])


# --------------------------------------------------------------------------- equilibrium

CASE_COLS = ("Case", "OutputCase", "LoadCase", "Load Case", "Output Case", "Combo", "case")
FORCE_SETS = (("F1", "F2", "F3"), ("FX", "FY", "FZ"), ("Fx", "Fy", "Fz"), ("fx", "fy", "fz"))


def equilibrium(path, expects=(), tol=0.01, case_col=None, force_cols=None):
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise InputError(f"{path} has no rows")
    cols = rows[0].keys()
    case_col = case_col or next((c for c in CASE_COLS if c in cols), None)
    if not case_col:
        raise InputError(f"no load case column found in {list(cols)}; pass --case-col")
    force_cols = force_cols or next((fs for fs in FORCE_SETS if all(c in cols for c in fs)), None)
    if not force_cols:
        raise InputError(f"no force columns found in {list(cols)}; pass --force-cols")
    step_col = next((c for c in ("StepType", "Step Type") if c in cols), None)
    sums, warnings = OrderedDict(), []
    for row in rows:
        key = row[case_col]
        step = (row.get(step_col) or "").strip() if step_col else ""
        if step and step.lower() in ("max", "min"):
            key = f"{key} ({step})"
            if f"{row[case_col]}: envelope" not in warnings:
                warnings.append(f"{row[case_col]}: envelope")
        s = sums.setdefault(key, OrderedDict((c, 0.0) for c in force_cols))
        for c in force_cols:
            s[c] += float(row[c] or 0.0)
    out = OrderedDict([("file", path), ("case_column", case_col), ("force_columns", list(force_cols)),
                       ("sums", OrderedDict((k, _clean(s)) for k, s in sums.items()))])
    if warnings:
        out["warnings"] = [w + " rows (Max/Min) are not simultaneous; their sums are not an equilibrium check"
                           for w in warnings]
    checks, failed = [], False
    for e in expects:
        m = re.match(r"^(.+):(\w+)=([-+]?[\d.eE+-]+)$", e)
        if not m:
            raise InputError(f"--expect {e!r}: use CASE:COLUMN=VALUE, e.g. DEAD:F3=94.2")
        case, col, val = m.group(1), m.group(2), float(m.group(3))
        if case not in sums or col not in sums[case]:
            raise InputError(f"--expect {e!r}: case or column not in the file")
        got = sums[case][col]
        scale = max(abs(val), max(abs(x) for x in sums[case].values()), 1e-9)
        diff = abs(got - val) / scale
        if diff <= tol:
            verdict = "agrees"
        elif abs(abs(got) - abs(val)) / scale <= tol:
            verdict = "opposite sign: reactions oppose the applied load, check the sign convention"
        else:
            verdict = "DOES NOT BALANCE"
            failed = True
        checks.append(OrderedDict([("case", case), ("column", col), ("expected", val), ("sum", r(got)),
                                   ("difference_pct", r(diff * 100, 3)), ("verdict", verdict)]))
    if checks:
        out["checks"] = checks
    return out, failed


def _clean(values):
    """Round, and show floating-point noise (below 1e-9 of the largest value) as 0."""
    big = max((abs(v) for v in values.values()), default=0.0)
    return OrderedDict((c, 0.0 if abs(v) <= 1e-9 * big else r(v)) for c, v in values.items())


# --------------------------------------------------------------------------- compare

FINGERPRINTS = (
    (9.81, "mass vs weight (kg or t entered where N or kN was meant, or the reverse)"),
    (2.0, "a load counted twice (self weight both automatic and added by hand), half a symmetric model, "
          "or a central point load vs a UDL with the same total (moment PL/4 vs wL2/8)"),
    (5.0, "UDL deflection with pinned vs fixed ends (5/384 vs 1/384)"),
    (4.0, "cantilever vs simple beam under the same UDL (moment wL2/2 vs wL2/8)"),
    (8 / 3, "cantilever tip load vs a UDL with the same total (deflection PL3/3EI vs wL4/8EI)"),
    (1.5, "UDL moment with pinned vs fixed ends (wL2/8 vs wL2/12), or a 1.5 load factor"),
    (1.35, "a 1.35 load factor applied on one side only"),
    (1.4, "a 1.4 load factor applied on one side only"),
    (1.6, "a 1.6 load factor on one side only, or a central point load vs a UDL with the same total "
          "(simple beam deflection PL3/48EI vs 5wL4/384EI)"),
    (1.05, "E = 200 GPa on one side and 210 GPa on the other"),
)


def compare(model, hand, tol=0.05, name=""):
    if hand == 0:
        raise InputError("the hand value is 0; compare a non-zero quantity")
    ratio = model / hand
    out = OrderedDict([("quantity", name), ("model", model), ("hand", hand), ("ratio", r(ratio, 5)),
                       ("difference_pct", r((ratio - 1) * 100, 3))])
    if ratio < 0:
        out["verdict"] = "opposite sign: check the sign convention or the load direction"
        out["hints"] = []
        return out, True
    if abs(ratio - 1) <= tol:
        out["verdict"] = "agrees"
        out["hints"] = []
        return out, False
    hints = []
    lg = math.log10(ratio)
    k = round(lg)
    if k != 0 and abs(lg - k) < 0.02:
        hints.append(f"a factor of 10^{k}: a unit error (mm/cm/m, N/kN, cm4/mm4/m4, MPa/GPa)")
    for f, text in FINGERPRINTS:
        for cand in (ratio, 1 / ratio):
            if abs(cand / f - 1) < 0.03:
                hints.append(f"ratio about {f:.3g}: {text}")
    out["verdict"] = "differs: find the cause before using the model value"
    out["hints"] = hints or ["no known fingerprint: compare the idealization (supports, releases, "
                             "load positions, section, shear deformation) step by step"]
    return out, True


# --------------------------------------------------------------------------- CLI

def _emit(obj):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def _load(text, kind_value, with_range):
    """'20kN/m@0-6' or '40kN@3m' -> tuple."""
    if "@" in text:
        val, where = text.split("@", 1)
    else:
        val, where = text, None
    v = parse(val, kind_value)
    if with_range:
        if where is None:
            return v, None, None
        a, b = re.split(r"(?<=[\dm])-(?=[\d.])", where, maxsplit=1)
        return v, parse(a, "length"), parse(b, "length")
    if where is None:
        raise InputError(f"point load {text!r} needs a position: P@x, e.g. 40kN@3m")
    return v, parse(where, "length")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("section", help="section properties")
    s.add_argument("shape", choices=["i", "rect", "chs", "rhs"])
    for a in ("--h", "--b", "--tw", "--tf", "--r", "--d", "--t"):
        s.add_argument(a)

    b = sub.add_parser("beam", help="continuous beam: reactions, M, V, deflection")
    b.add_argument("--spans", required=True, help="span lengths, comma separated: 6,8 or 6000mm,8000mm")
    b.add_argument("--supports", required=True, help="one per span end: pin, roller, fixed, free")
    b.add_argument("--udl", action="append", default=[], help="w or w@a-b, downward: 20kN/m or 15@0-6")
    b.add_argument("--point", action="append", default=[], help="P@x, downward: 40kN@3m")
    b.add_argument("--E", required=True, help="modulus: 210GPa")
    b.add_argument("--I", required=True, help="second moment of area: 8356cm4")
    b.add_argument("--G", help="shear modulus, with --Av to include shear deformation: 81GPa")
    b.add_argument("--Av", help="shear area: 25.7cm2")
    b.add_argument("--elements", type=int, default=400)

    e = sub.add_parser("equilibrium", help="sum reactions per load case from a CSV")
    e.add_argument("csv")
    e.add_argument("--expect", action="append", default=[], help="CASE:COLUMN=VALUE, e.g. DEAD:F3=94.2")
    e.add_argument("--tol", default="1%", help="relative tolerance, default 1%%")
    e.add_argument("--case-col")
    e.add_argument("--force-cols", help="comma separated, e.g. FX,FY,FZ")

    c = sub.add_parser("compare", help="ratio of a model value to a hand value, with likely causes")
    c.add_argument("model", type=float)
    c.add_argument("hand", type=float)
    c.add_argument("--name", default="")
    c.add_argument("--tol", default="5%")

    args = ap.parse_args(argv)

    def tol(text):
        return float(text.rstrip("%")) / (100 if text.endswith("%") else 1)

    try:
        if args.cmd == "section":
            L = lambda v, n: parse(v, "length") if v is not None else _missing(n)
            if args.shape == "i":
                res = section_i(L(args.h, "--h"), L(args.b, "--b"), L(args.tw, "--tw"), L(args.tf, "--tf"),
                                parse(args.r, "length") if args.r else 0.0)
            elif args.shape == "rect":
                res = section_rect(L(args.h, "--h"), L(args.b, "--b"))
            elif args.shape == "chs":
                res = section_chs(L(args.d, "--d"), L(args.t, "--t"))
            else:
                res = section_rhs(L(args.h, "--h"), L(args.b, "--b"), L(args.t, "--t"))
            _emit(res)
            return 0
        if args.cmd == "beam":
            spans = [parse(x, "length") for x in args.spans.split(",")]
            supports = [x.strip().lower() for x in args.supports.split(",")]
            L_tot = sum(spans)
            udls = []
            for t in args.udl:
                w, a, bb = _load(t, "line", True)
                udls.append((w, 0.0 if a is None else a, L_tot if bb is None else bb))
            points = [_load(t, "force", False) for t in args.point]
            E, I = parse(args.E, "stress"), parse(args.I, "inertia")
            GAv = None
            if args.G or args.Av:
                if not (args.G and args.Av):
                    raise InputError("shear deformation needs both --G and --Av")
                GAv = parse(args.G, "stress") * parse(args.Av, "area")
            res = beam(spans, supports, E * I, udls, points, GAv, args.elements)
            res["input"] = OrderedDict([("spans_m", spans), ("supports", supports),
                                        ("udls_kN_m", [[w, a, bb] for w, a, bb in udls]),
                                        ("points_kN", [[P, x] for P, x in points]),
                                        ("EI_kNm2", r(E * I)), ("GAv_kN", r(GAv) if GAv else None)])
            _emit(res)
            return 0
        if args.cmd == "equilibrium":
            fc = tuple(x.strip() for x in args.force_cols.split(",")) if args.force_cols else None
            res, failed = equilibrium(args.csv, args.expect, tol(args.tol), args.case_col, fc)
            _emit(res)
            return 1 if failed else 0
        if args.cmd == "compare":
            res, failed = compare(args.model, args.hand, tol(args.tol), args.name)
            _emit(res)
            return 1 if failed else 0
    except (InputError, OSError) as exc:
        _emit({"error": str(exc)})
        return 1
    return 0


def _missing(name):
    raise InputError(f"{name} is required for this shape")


if __name__ == "__main__":
    sys.exit(main())
