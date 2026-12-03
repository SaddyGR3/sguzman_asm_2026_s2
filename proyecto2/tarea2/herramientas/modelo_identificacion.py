"""Modelo local de frenado con observaciones promediadas sobre ventanas del sensor.

Se ajusta dn/dt = -a-b*n en giro libre y dn/dt = -a-b*n-c a un ángulo fijo.
La primera ventana de cada corrida fija su condición inicial y no entra en el coste.
"""
from copy import deepcopy
import math
import hashlib
import json
from pathlib import Path

from identificar_capturas import RevisionEnsayo


B_MAXIMO = 5.0


def _log_phi(x):
    """Logaritmo de la media de exp(x*s) en s entre cero y uno."""
    if abs(x) < 1e-3:
        return x / 2 + x*x / 24 - x**4 / 2880
    return math.log(math.expm1(x) / x)


def observacion(intervalos, b):
    """Razón de exponenciales promediadas y respuesta al término constante."""
    primero = intervalos[0]
    t0 = primero['t_inicio_s']
    T0 = primero['t_fin_s'] - t0
    razones, q = [], []
    for p in intervalos:
        T = p['t_fin_s'] - p['t_inicio_s']
        if b == 0:
            razones.append(1.0)
            q.append((p['t_inicio_s'] + p['t_fin_s'] - t0 - primero['t_fin_s']) / 2)
        else:
            log_r = -b * (p['t_inicio_s'] - t0) + _log_phi(-b * T) - _log_phi(-b * T0)
            razones.append(math.exp(log_r))
            q.append(-math.expm1(log_r) / b)
    return razones, q


def _preparar(e, banda):
    puntos = [dict(p) for p in e.intervalos if banda[0] <= p['rpm'] <= banda[1]]
    if len(puntos) < 3:
        raise ValueError('El ensayo ' + str(e.numero) + ' de ' + e.carpeta.name +
                         ' no tiene tres mediciones dentro de la banda común de ajuste.')
    anterior = -math.inf
    for p in puntos:
        valores = [p.get(k, math.nan) for k in ('rpm', 't_inicio_s', 't_fin_s', 't_centro_s')]
        if (not all(math.isfinite(x) for x in valores) or p['rpm'] <= 0
                or p['t_fin_s'] <= p['t_inicio_s'] or p['t_centro_s'] <= anterior):
            raise ValueError('Hay ventanas de medición inválidas o desordenadas.')
        anterior = p['t_centro_s']
    if puntos[-1]['t_centro_s'] - puntos[0]['t_centro_s'] < .25:
        raise ValueError('El tramo conservado es demasiado breve para ajustar el modelo.')
    return puntos


def _coeficiente(grupos, b, a_base=0):
    numerador, denominador = 0.0, 0.0
    for puntos in grupos:
        r, q = observacion(puntos, b)
        y0 = puntos[0]['rpm']
        for p, ri, qi in zip(puntos[1:], r[1:], q[1:]):
            numerador += qi * (y0 * ri - a_base * qi - p['rpm'])
            denominador += qi * qi
    if denominador <= 1e-15:
        raise ValueError('El tramo no permite estimar una desaceleración.')
    return numerador / denominador


def _perfil(grupos, b):
    a = max(0.0, _coeficiente(grupos, b))
    coste = 0.0
    for puntos in grupos:
        r, q = observacion(puntos, b)
        coste += sum((puntos[0]['rpm'] * ri - a * qi - p['rpm'])**2
                     for p, ri, qi in zip(puntos[1:], r[1:], q[1:]))
    return coste, a


def _ajustar_libre(grupos):
    # Perfil de un parámetro. Para cada b se resuelve a por mínimos cuadrados.
    rejilla = [0.0] + [math.exp(math.log(1e-7) + i * math.log(B_MAXIMO / 1e-7) / 100) for i in range(101)]
    valores = [_perfil(grupos, b) for b in rejilla]
    indice = min(range(len(rejilla)), key=lambda i: valores[i][0])
    lo, hi = rejilla[max(0, indice - 1)], rejilla[min(len(rejilla) - 1, indice + 1)]
    proporcion = (math.sqrt(5) - 1) / 2
    x, y = hi - proporcion * (hi - lo), lo + proporcion * (hi - lo)
    fx, fy = _perfil(grupos, x)[0], _perfil(grupos, y)[0]
    for _ in range(75):
        if fx < fy:
            hi, y, fy = y, x, fx
            x = hi - proporcion * (hi - lo)
            fx = _perfil(grupos, x)[0]
        else:
            lo, x, fx = x, y, fy
            y = lo + proporcion * (hi - lo)
            fy = _perfil(grupos, y)[0]
    candidatos = [(valores[indice][0], valores[indice][1], rejilla[indice])]
    for b in (0, B_MAXIMO, (lo + hi) / 2):
        coste, a = _perfil(grupos, b)
        candidatos.append((coste, a, b))
    coste, a, b = min(candidatos)
    if b >= B_MAXIMO * .999:
        raise ValueError('El ajuste alcanza el límite de búsqueda de b. Revisa las capturas y el modelo.')
    if not all(math.isfinite(x) for x in (coste, a, b)):
        raise ValueError('El ajuste no produce parámetros finitos.')
    return a, b, coste



def _velocidad_final(media, duracion, a, b):
    """Comprueba que el modelo siga positivo al final de la ventana observada."""
    x = b * duracion
    if abs(x) < 1e-3:
        factor = 1 - x/2 + x*x/12 - x**4/720
        respuesta = duracion * (.5 - x/12 + x**3/720)
    else:
        factor = x * math.exp(-x) / -math.expm1(-x)
        respuesta = (1 - factor) / b
    return media * factor - a * respuesta

def huella(datos):
    texto = json.dumps(datos, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    return hashlib.sha256(texto.encode('utf-8')).hexdigest()


def registrar_ensayo(e):
    return dict(identidad=list(e.identidad), fuente=e.fuente, modo=e.modo, angulo=e.angulo,
        configuracion=deepcopy(e.configuracion), fin_ms=e.fin_ms, final=e.final,
        intervalos=deepcopy(e.intervalos), avisos=list(e.avisos),
        descartadas=e.descartadas, repetidas=e.repetidas,
        seleccion=deepcopy(getattr(e, 'seleccion', {})))


def recuperar_ensayo(datos):
    identidad = datos['identidad']
    if len(identidad) != 5:
        raise ValueError('La identidad del ensayo guardado es inválida.')
    e = RevisionEnsayo(Path(identidad[0]), identidad[1], identidad[4], identidad[2], identidad[3],
        datos['modo'], datos['fuente'], deepcopy(datos['configuracion']),
        fin_ms=datos['fin_ms'], final=datos['final'], angulo=datos['angulo'],
        intervalos=deepcopy(datos['intervalos']), avisos=list(datos['avisos']),
        descartadas=datos['descartadas'], repetidas=datos['repetidas'])
    e.identidad_guardada = tuple(identidad)
    e.seleccion = deepcopy(datos.get('seleccion', {}))
    return e


def _validar_seleccion(ensayos, angulos):
    if any(e is None for e in ensayos):
        raise ValueError('Selecciona una corrida reservada por condición.')
    if len({e.identidad for e in ensayos}) != len(ensayos):
        raise ValueError('Todos los ensayos deben ser distintos. No reutilices una corrida reservada.')
    if any(not e.utilizable or e.modo != 'FIJO' for e in ensayos):
        raise ValueError('Todos los ensayos deben superar la revisión y tener ángulo fijo.')
    if len({e.fuente for e in ensayos}) != 1 or ensayos[0].fuente not in ('ESP32', 'SIMULACION'):
        raise ValueError('Usa ensayos de la misma fuente, sin mezclar reales y simulados.')
    sensores = {(e.configuracion.get('marcas_efectivas'), e.configuracion.get('intervalos_efectivos')) for e in ensayos}
    if len(sensores) != 1 or any(m not in (1, 2, 6) or n not in (1, m) for m, n in sensores):
        raise ValueError('No mezcles distintas configuraciones del sensor en una identificación.')
    if any(e.angulo != angulo for e, angulo in zip(ensayos, angulos)):
        raise ValueError('Los ángulos registrados no corresponden a los grupos seleccionados.')
    if any(len(e.intervalos) < 3 for e in ensayos):
        raise ValueError('Faltan mediciones para ajustar o comprobar el modelo.')


def _evaluar(e, puntos, modelo, grupo, uso):
    a, b = modelo['a_rpm_s'], modelo['b_s_inversa']
    extra = 0 if grupo == 'libre' else modelo['c_rpm_s']
    r, q = observacion(puntos, b)
    pred = [puntos[0]['rpm'] * ri - (a + extra) * qi for ri, qi in zip(r, q)]
    extremos = [_velocidad_final(v, p['t_fin_s'] - p['t_inicio_s'], a + extra, b)
                for p, v in zip(puntos, pred)]
    if not all(math.isfinite(x) and x > 0 for x in pred + extremos):
        raise ValueError('La predicción sale del rango positivo en el tramo observado. Revisa la banda y el modelo.')
    errores = [v - p['rpm'] for v, p in zip(pred[1:], puntos[1:])]
    grafica = [dict(t_pc_s=p['t_centro_s'], rpm=p['rpm'], modelo=v, error_rpm=v-p['rpm'],
        evaluada=i > 0, t_inicio_s=p['t_inicio_s'], t_fin_s=p['t_fin_s'])
        for i, (p, v) in enumerate(zip(puntos, pred))]
    return dict(identidad=e.identidad, grupo=grupo, uso=uso,
        condicion_inicial=deepcopy(puntos[0]), mediciones=len(puntos),
        mediciones_disponibles=len(e.intervalos), cobertura=100 * len(puntos) / len(e.intervalos),
        muestras_evaluadas=len(errores), mae=sum(abs(x) for x in errores) / len(errores),
        rmse=math.sqrt(sum(x*x for x in errores) / len(errores)),
        max_error=max(abs(x) for x in errores), sesgo=sum(errores) / len(errores),
        grafica=grafica, registro=registrar_ensayo(e))


def estimar_modelo(libres_ajuste, frenos_ajuste, angulo_libre=45, angulo_freno=35):
    """Fija el modelo usando exclusivamente cuatro corridas de ajuste."""
    if len(libres_ajuste) != 2 or len(frenos_ajuste) != 2:
        raise ValueError('Selecciona dos ensayos de ajuste por condición.')
    if not (all(math.isfinite(x) and 0 <= x <= 180 for x in (angulo_libre, angulo_freno))
            and angulo_libre != angulo_freno):
        raise ValueError('Los ángulos de giro libre y frenado deben ser distintos y válidos.')
    elegidos = list(libres_ajuste) + list(frenos_ajuste)
    _validar_seleccion(elegidos, [angulo_libre]*2 + [angulo_freno]*2)
    banda = (max(min(p['rpm'] for p in e.intervalos) for e in elegidos),
             min(max(p['rpm'] for p in e.intervalos) for e in elegidos))
    if banda[1] - banda[0] < 10:
        raise ValueError('Las cuatro corridas de ajuste necesitan una banda común mayor de 10 RPM.')
    datos = [_preparar(e, banda) for e in elegidos]
    a, b, coste = _ajustar_libre(datos[:2])
    c = _coeficiente(datos[2:], b, a)
    if not math.isfinite(c) or c < -1e-7:
        raise ValueError('El ángulo elegido no aporta frenado adicional según estas capturas. Revisa los grupos y el montaje.')
    c = max(0.0, c)
    avisos = ['Modelo local para los dos ángulos seleccionados y la banda común de las corridas de ajuste.',
        'La primera medición de cada tramo fija su condición inicial y queda fuera de las métricas.',
        'Las corridas reservadas no participan en el ajuste ni en la elección de la banda.',
        'La comprobación evalúa solo las mediciones dentro de la banda indicada, sin certificar el ensayo completo.',
        'El resultado no cambia el modelo ni las ganancias de la ESP32.']
    if any(any('manualmente' in aviso for aviso in e.avisos) for e in elegidos):
        avisos.append('Se usaron ventanas del sensor confirmadas manualmente en capturas antiguas.')
    if elegidos[0].fuente == 'SIMULACION':
        avisos.append('Modelo de datos simulados. No identifica la maqueta física.')
    if min(len(p) for p in datos) < 8:
        avisos.append('Alguna corrida conserva menos de ocho mediciones. Interpreta el ajuste con cautela.')
    if a == 0 or b < 1e-7 or c == 0:
        avisos.append('Algún coeficiente queda en cero. Los datos pueden no distinguir todos los efectos del modelo.')
    variacion = min(_perfil(datos[:2], min(B_MAXIMO, b + max(.001, .1*b)))[0],
                    _perfil(datos[:2], max(0, b - max(.001, .1*b)))[0]) - coste
    if variacion < max(.01, .01 * coste):
        avisos.append('Distintos valores cercanos de b producen errores parecidos. Sus coeficientes pueden ser poco precisos.')
    modelo = dict(version=1, a_rpm_s=a, b_s_inversa=b, c_rpm_s=c, angulo_libre=angulo_libre,
        angulo_freno=angulo_freno, banda_rpm=list(banda), fuente=elegidos[0].fuente,
        sensor=dict(marcas=elegidos[0].configuracion['marcas_efectivas'],
                    intervalos=elegidos[0].configuracion['intervalos_efectivos']), avisos=avisos)
    modelo['ajuste'] = [_evaluar(e, puntos, modelo, 'libre' if i < 2 else 'freno', 'ajuste')
        for i, (e, puntos) in enumerate(zip(elegidos, datos))]
    modelo['id_modelo'] = huella(modelo)
    return modelo


def validar_modelo(modelo):
    if modelo.get('version') != 1 or modelo.get('id_modelo') != huella({k:v for k,v in modelo.items() if k != 'id_modelo'}):
        raise ValueError('El modelo guardado está incompleto, fue modificado o usa otra versión.')
    coeficientes = [modelo[k] for k in ('a_rpm_s', 'b_s_inversa', 'c_rpm_s')]
    if (not all(isinstance(x, (float, int)) and math.isfinite(x) and x >= 0 for x in coeficientes)
            or modelo['b_s_inversa'] >= B_MAXIMO):
        raise ValueError('Los coeficientes del modelo son inválidos.')
    if len(modelo['ajuste']) != 4:
        raise ValueError('El modelo debe conservar sus cuatro corridas de ajuste.')


def comprobar_modelo(modelo, libre_reservada, freno_reservado):
    """Predice con parámetros fijos. Nunca llama al ajuste de coeficientes."""
    validar_modelo(modelo)
    ajuste = [recuperar_ensayo(c['registro']) for c in modelo['ajuste']]
    todos = ajuste + [libre_reservada, freno_reservado]
    _validar_seleccion(todos, [modelo['angulo_libre']]*2 + [modelo['angulo_freno']]*2
        + [modelo['angulo_libre'], modelo['angulo_freno']])
    reservadas = [_evaluar(e, _preparar(e, modelo['banda_rpm']), modelo, grupo, 'reservada')
        for e, grupo in ((libre_reservada, 'libre'), (freno_reservado, 'freno'))]
    r = {k: deepcopy(modelo[k]) for k in ('a_rpm_s', 'b_s_inversa', 'c_rpm_s',
        'angulo_libre', 'angulo_freno', 'banda_rpm', 'fuente', 'avisos')}
    r['modelo'] = deepcopy(modelo)
    r['corridas'] = deepcopy(modelo['ajuste'][:2]) + [reservadas[0]] + deepcopy(modelo['ajuste'][2:]) + [reservadas[1]]
    r['comprobacion'] = []
    for indice, grupo in enumerate(('libre', 'freno')):
        ajustadas = [c for c in modelo['ajuste'] if c['grupo'] == grupo]
        n = sum(c['muestras_evaluadas'] for c in ajustadas)
        rmse_ajuste = math.sqrt(sum(c['rmse']**2*c['muestras_evaluadas'] for c in ajustadas) / n)
        c = reservadas[indice]
        r['comprobacion'].append(dict(grupo=grupo, identidad=c['identidad'],
            rmse_ajuste=rmse_ajuste, rmse_reservada=c['rmse'], mae_reservada=c['mae'],
            max_error=c['max_error'], sesgo=c['sesgo'], cobertura=c['cobertura'],
            mediciones=c['mediciones'], mediciones_disponibles=c['mediciones_disponibles'],
            muestras_evaluadas=c['muestras_evaluadas']))
    if any(c['mediciones'] < 8 for c in reservadas):
        r['avisos'].append('Alguna corrida reservada tiene menos de ocho mediciones dentro de la banda.')
    r['avisos'].append('Los errores se muestran sin declarar aprobado o rechazado. No se ha fijado una tolerancia física de aceptación.')
    return r


def ajustar_modelo(libres_ajuste, libre_reservada, frenos_ajuste, freno_reservado,
                   angulo_libre=45, angulo_freno=35):
    modelo = estimar_modelo(libres_ajuste, frenos_ajuste, angulo_libre, angulo_freno)
    return comprobar_modelo(modelo, libre_reservada, freno_reservado)
