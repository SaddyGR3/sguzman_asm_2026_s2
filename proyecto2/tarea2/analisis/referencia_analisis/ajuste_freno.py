"""Ajuste del freno por angulo: dn/dt = -(A+c0) - (B+c1) n, desde corridas de angulo fijo.
Cada archivo: serial de UN ensayo fijo (lineas 't_ms,rpm,...' y el evento ENSAYO_FIJO_INICIO).
Uso: python3 ajuste_freno.py f35a.txt f34a.txt ..."""
import sys, re
import numpy as np
from scipy.optimize import least_squares

A, B = 41.342, 0.05481


def load(path):
    t = []; n = []; t0 = None
    for line in open(path):
        line = line.strip()
        m = re.match(r'#EVENT,(\d+),ENSAYO_FIJO_INICIO', line)
        if m: t0 = int(m.group(1))
        if line.startswith('#') or not line: continue
        p = line.split(',')
        if len(p) == 3:
            try: t.append(float(p[0])); n.append(float(p[1]))
            except ValueError: pass
    t = np.array(t); n = np.array(n)
    m = (t >= t0) & (n >= 100); t = (t[m] - t[m][0]) / 1000; n = n[m]
    keep = np.r_[True, np.diff(n) != 0]; return t[keep], n[keep]


def modelo(c0, c1, n0, t):
    aa, bb = A + c0, B + c1
    return (n0 + aa / bb) * np.exp(-bb * t) - aa / bb


for path in sys.argv[1:]:
    t, n = load(path)
    r1 = least_squares(lambda p: modelo(p[0], 0, p[1], t) - n, [200, 1290])
    r2 = least_squares(lambda p: modelo(p[0], p[1], p[2], t) - n, [130, 0.1, 1290])
    print(f"{path}: c_const={r1.x[0]:.0f} (rmse {np.sqrt(np.mean(r1.fun**2)):.1f})  "
          f"c0={r2.x[0]:.0f} c1={r2.x[1]:.3f} (rmse {np.sqrt(np.mean(r2.fun**2)):.1f})")
