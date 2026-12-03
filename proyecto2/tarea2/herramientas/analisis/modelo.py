"""Fórmulas de referencia_analisis/{polos,validar,ajuste_freno}.py.

Ajuste comparativo en memoria. El margen replica el barrido multiplicativo de polos.py,
incluido su límite de búsqueda (200). Solo requiere numpy.
"""
import numpy as np

A, B, TS = 41.342, 0.05481, 0.02
ANGULOS = np.array([30, 32, 34, 35, 36, 37, 38, 45])
C0 = np.array([264, 171, 117, 60.5, 25.5, 8, 3, 0])
C1 = np.array([0.279, 0.172, 0.089, 0.031, 0.010, 0.004, 0.001, 0])
ANTICIPACION = ((37, 0), (36, 12), (35, 73), (34, 206), (32, 360))
TIEMPOS = ((45, 17.5), (37, 14.8), (36, 14.8), (35, 8.7), (34, 4.6), (32, 2.8))
# nombre, ángulo, u, c1, K: valores locales explícitos de polos.py.
PUNTOS = (("suave", 35.5, .73, .020, 793),
          ("medio", 34.5, .81, .060, 1729),
          ("fuerte", 33., .92, .130, 1001))


def velocidad(t, angulo, n0=1300):
    """Solución de ajuste_freno.py, detenida en cero (no giro inverso)."""
    aa = A + np.interp(angulo, ANGULOS, C0)
    p = B + np.interp(angulo, ANGULOS, C1)
    return np.maximum(0, (n0 + aa / p) * np.exp(-p * np.asarray(t)) - aa / p)


def validar_ganancias(kp, ki):
    if not np.all(np.isfinite([kp, ki])) or kp < 0 or ki < 0:
        raise ValueError('Kp y Ki deben ser finitos y no negativos.')


def ceros_pi(kp=.005, ki=.008, ts=TS):
    validar_ganancias(kp, ki)
    return (-ki / kp if kp else None,
            kp / (kp + ki * ts) if kp + ki * ts else None)


def polinomios(K, p, d=0, kp=.005, ki=.008, ts=TS):
    """Denominador abierto y numerador positivo del lazo, grados alineados."""
    validar_ganancias(kp, ki)
    if not isinstance(d, (int, np.integer)) or d < 0:
        raise ValueError('El retardo debe ser un entero no negativo.')
    if ts not in (.02, .05):
        raise ValueError('Ts admitido: 20 o 50 ms.')
    alpha = np.exp(-p * ts)
    kd = K * (1 - alpha) / p
    den = np.polymul(np.polymul([1, -1], [1, -alpha]), np.r_[1, np.zeros(d)])
    num = np.r_[np.zeros(len(den) - 2), kd * (kp + ki * ts), -kd * kp]
    return den, num


def polos_z(K, p, d=0, kp=.005, ki=.008, g=1., ts=TS):
    den, num = polinomios(K, p, d, kp, ki, ts)
    return np.roots(den + g * num)


def margen(K, p, d=0, kp=.005, ki=.008, ts=TS):
    g = 1.
    while g < 200 and max(abs(polos_z(K, p, d, kp, ki, g, ts))) < 1:
        g *= 1.02
    return g


def analizar(punto, kp=.005, ki=.008, d=0, ts=TS):
    _, _, _, c1, K = punto
    p = B + c1
    validar_ganancias(kp, ki)
    wn = np.sqrt(K * ki)
    z = polos_z(K, p, d, kp, ki, ts=ts)
    return dict(p=p, tau=1 / p, K=K, alpha=np.exp(-p * ts),
                s=np.roots([1, p + K * kp, K * ki]), z=z, wn=wn,
                zeta=(p + K * kp) / (2 * wn) if wn else np.nan,
                radio=max(abs(z)), margen=margen(K, p, d, kp, ki, ts))


def escalon(punto, kp=.005, ki=.008, d=0, duracion=6, ts=TS):
    """δn/δref = L/(1+L), sin saturación, anticipación ni cuantización.

    Evalúa la ecuación en diferencias del cociente num/(den+num), con
    condiciones iniciales cero. El signo positivo sigue e=n-ref y G<0.
    """
    _, _, _, c1, K = punto
    den, num = polinomios(K, B + c1, d, kp, ki, ts)
    cerrado = den + num
    t = np.arange(round(duracion / ts) + 1) * ts
    y = np.zeros(len(t))
    for k in range(len(t)):
        entrada = np.sum(num[:min(k + 1, len(num))])
        pasados = sum(cerrado[j] * y[k-j] for j in range(1, min(k + 1, len(cerrado))))
        y[k] = (entrada - pasados) / cerrado[0]
    return t, y


def elegir_ganancias(confirmadas=None, campos=None):
    """Prioridad por ganancia: confirmación ESP32, campo, valor documentado."""
    valores, fuentes = [], []
    for clave, defecto in (('kp', .005), ('ki', .008)):
        for datos, fuente in ((confirmadas or {}, 'ESP32'), (campos or {}, 'campo'),
                              ({clave: defecto}, 'documentado')):
            valor = datos.get(clave)
            if valor is not None and np.isfinite(valor) and valor >= 0:
                valores.append(float(valor))
                fuentes.append(f'{clave.upper()}: {fuente}')
                break
    return (*valores, ', '.join(fuentes))


def curva(t, c0, c1, n0):
    p = B + c1
    t = np.asarray(t)
    # expm1 conserva precisión para polos cercanos a cero.
    return n0 * np.exp(-p*t) + (A+c0) * np.expm1(-p*t) / p


def ajustar_corrida(puntos):
    """Proyección variable: búsqueda 1D de p, LS lineal para n0 y a+c0.

    Usa todas las muestras finitas desde t=0 con RPM >=100. p positivo en
    [1e-6, 100] s^-1; no impone signo a c0/c1 (como ajuste_freno.py).
    """
    datos = np.asarray(puntos, dtype=float)
    datos = datos[np.isfinite(datos).all(axis=1) & (datos[:, 0] >= 0) & (datos[:, 1] >= 100)]
    if len(datos) < 4 or len(np.unique(datos[:, 0])) < 4:
        raise ValueError('Se requieren al menos cuatro tiempos distintos con RPM ≥ 100.')
    t, n = datos.T
    def evaluar(p):
        matriz = np.column_stack((np.exp(-p*t), np.expm1(-p*t)/p))
        parametros = np.linalg.lstsq(matriz, n, rcond=None)[0]
        return np.mean((matriz @ parametros - n)**2), parametros
    rejilla = np.geomspace(1e-6, 100, 600)
    indice = int(np.argmin([evaluar(p)[0] for p in rejilla]))
    lo, hi = rejilla[max(0, indice-1)], rejilla[min(len(rejilla)-1, indice+1)]
    for _ in range(80):
        x, y = lo + (hi-lo)*.38196601125, lo + (hi-lo)*.61803398875
        if evaluar(x)[0] < evaluar(y)[0]:
            hi = y
        else:
            lo = x
    p = (lo+hi)/2
    error, (n0, aa) = evaluar(p)
    return dict(c0=aa-A, c1=p-B, p=p, n0=n0, rmse=np.sqrt(error), datos=datos,
                limite=indice in (0, len(rejilla)-1))


def ganancias_vecinas(promedios):
    """K entre ángulos vecinos, orientado hacia u creciente (θ decreciente)."""
    orden = sorted(promedios, reverse=True)
    return [(alto, bajo, ((promedios[bajo]['c0'] + 800*promedios[bajo]['c1']) -
                         (promedios[alto]['c0'] + 800*promedios[alto]['c1'])) / ((alto-bajo)/13))
            for alto, bajo in zip(orden, orden[1:])]
