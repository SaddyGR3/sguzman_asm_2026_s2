"""Polos y ceros del lazo PI + planta local, en s y en z (con retardo).
Uso: python3 polos.py [Kp] [Ki]   (por defecto 0.005 0.008)"""
import sys
import numpy as np

Ts = 0.02          # periodo de muestreo (s)
b = 0.05481        # friccion viscosa del giro libre (1/s)
Kp = float(sys.argv[1]) if len(sys.argv) > 1 else 0.005
Ki = float(sys.argv[2]) if len(sys.argv) > 2 else 0.008
# (nombre, angulo, u, c1 [1/s], K [RPM/s por unidad de u] = pendiente local de la tabla de freno)
PUNTOS = [("suave", 35.5, 0.73, 0.020, 793), ("medio", 34.5, 0.81, 0.060, 1729), ("fuerte", 33.0, 0.92, 0.130, 1001)]


def polos_z(K, p, d, g=1.0):
    """Raices de (z-1)(z-a) z^d + g*K(1-a)/p ((Kp+Ki Ts) z - Kp) = 0"""
    a = np.exp(-p * Ts)
    Kd = K * (1 - a) / p
    den = np.polymul(np.polymul([1, -1], [1, -a]), np.r_[1, np.zeros(d)])
    num = np.r_[np.zeros(len(den) - 2), Kd * (Kp + Ki * Ts), -Kd * Kp]
    return np.roots(den + g * num)


def margen(K, p, d):
    g = 1.0
    while g < 200 and max(abs(polos_z(K, p, d, g))) < 1:
        g *= 1.02
    return g


print(f"C(s)=Kp+Ki/s: polo 0, cero {-Ki/Kp:.3f}")
print(f"C(z)=((Kp+KiTs)z-Kp)/(z-1): polo 1, cero {Kp/(Kp+Ki*Ts):.4f}")
for nom, th, u, c1, K in PUNTOS:
    p = b + c1
    sc = np.roots([1, p + K * Kp, K * Ki])            # s^2 + (p+K Kp) s + K Ki = 0
    wn = np.sqrt(K * Ki); zeta = (p + K * Kp) / (2 * wn)
    print(f"\n[{nom}] th={th} u={u} G(s)=-{K}/(s+{p:.3f})  polo z planta={np.exp(-p*Ts):.5f}")
    print(f"  lazo cerrado s: {np.round(sc, 2)}  wn={wn:.2f} zeta={zeta:.2f}")
    for d in (0, 2, 6):
        r = polos_z(K, p, d)
        print(f"  z, retardo {d*20:3d} ms: |z|max={max(abs(r)):.4f} margen x{margen(K, p, d):.1f}  polos={np.round(r[np.argsort(-abs(r))][:3], 4)}")
