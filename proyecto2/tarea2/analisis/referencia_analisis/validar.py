"""Simulacion no lineal (planta medida + controlador del firmware) y comparacion con una corrida real.
Uso: python3 validar.py corridas_finales.csv [BLOQUE] [n0]   p.ej. ALIN2 1300"""
import sys, csv, collections
import numpy as np

A, B = 41.342, 0.05481; Ts = 0.02; Kp = 0.005; Ki = 0.008
ANG = np.array([30, 32, 34, 35, 36, 37, 38, 45])
C0 = np.array([264, 171, 117, 60.5, 25.5, 8, 3, 0])
C1 = np.array([0.279, 0.172, 0.089, 0.031, 0.010, 0.004, 0.001, 0])
TANG = np.array([32, 34, 35, 36, 37]); TDEC = np.array([360, 206, 73, 12, 0])   # tabla de anticipacion


def freno(th, n): return np.interp(th, ANG, C0) + np.interp(th, ANG, C1) * n


def uff(extra):
    if extra <= 0: return 0.0
    th = np.interp(extra, TDEC[::-1], TANG[::-1]); return (45 - th) / 13


def sim(n0, T=6.0, retardo_servo=0.04, dur=8):
    n = n0; t = 0; dt = 0.001; ang = 45.0; acc = 0; rev = collections.deque(); I = 0
    out = []; cola = collections.deque(); meas = n0; tsig = 0
    while t < dur and n > 20:
        acc += n / 60 * 6 * dt                      # 6 huecos por vuelta
        if acc >= 1:
            acc -= 1; rev.append(t)
            if len(rev) > 7: rev.popleft()
            if len(rev) == 7: meas = 60 / (rev[-1] - rev[0])   # RPM por vuelta completa
        if t >= tsig - 1e-9:
            tsig += Ts; ref = max(0, n0 * (1 - t / T)); e = meas - ref
            u_ff = uff(n0 / T - A - B * ref); u = u_ff + Kp * e + I
            if not ((u >= 1 and e > 0) or (u <= 0 and e < 0)): I = np.clip(I + Ki * e * Ts, -1, 1)
            u = min(1, max(0, u_ff + Kp * e + I))
            cola.append((t + retardo_servo, round(45 - 13 * u))); out.append((t, ref, meas, u))
        while cola and cola[0][0] <= t: ang = cola.popleft()[1]
        n += (-A - B * n - freno(ang, n)) * dt; t += dt
    return np.array(out)      # t, ref, rpm medida, u


if __name__ == "__main__":
    path = sys.argv[1]; bloque = sys.argv[2] if len(sys.argv) > 2 else "ALIN2"
    n0 = float(sys.argv[3]) if len(sys.argv) > 3 else 1300
    s = sim(n0); m = s[s[:, 1] > 300]; e = m[:, 2] - m[:, 1]
    print(f"SIM {n0:.0f}: RMSE {np.sqrt(np.mean(e**2)):.1f} RPM, u medio {m[:, 3].mean():.2f}")
    x = np.array([[float(r['t_ms'])/1000, float(r['ref']), float(r['rpm']) if r['rpm'] else np.nan,
                   float(r['u']) if r['u'] else np.nan] for r in csv.DictReader(open(path)) if r['bloque'] == bloque])
    x = x[(x[:, 1] > 300) & ~np.isnan(x[:, 2])]
    ns = np.interp(x[:, 0], s[:, 0], s[:, 2]); us = np.interp(x[:, 0], s[:, 0], s[:, 3])
    print(f"{bloque}: sim vs medida {np.sqrt(np.mean((ns-x[:, 2])**2)):.1f} RPM rms, u {np.sqrt(np.nanmean((us-x[:, 3])**2)):.2f} rms")
