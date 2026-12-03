"""Lectura y comparación de ensayos PID, sin modificar las capturas originales."""
from __future__ import annotations

from bisect import bisect_left
import csv
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
from catalogo_capturas import resolver_carpeta_captura

AB_CONFIGURACION = tuple('AB_CFG_' + k for k in ('MODO', 'VENTANA', 'TOLERANCIA', 'CONFIRMACION', 'HUECO', 'EXCESO', 'MINIMA', 'LIBERACION', 'AUMENTO'))

CONFIGURACION = (
    'PID_PERIODO_US', 'PID_KP_X1000000', 'PID_KI_X1000000', 'PID_KD_X1000000',
    'REFERENCIA_TIPO', 'REFERENCIA_FORMA_X1000', 'ENSAYO_DURACION_MS', 'RPM_INICIAL_X100',
    'MARCAS_POR_VUELTA', 'MEDICION_INTERVALOS', 'MEDICION_VUELTA_COMPLETA',
    'PID_ANGULO_MINIMO', 'PID_ANGULO_LIBERADO', 'PID_ANTICIPACION',
    'PID_MODELO_ANTICIPACION', 'PID_PRECARGA_X1000000', 'PID_BASE_INICIAL_X1000000',
    'PERFIL_INICIO_RPM',
    'PID_REGION_MODO', 'PID_REGION_UMBRAL_RPM', 'PID_REGION_BANDA_RPM',
    'PID_ALTA_KP_X1000000', 'PID_ALTA_KI_X1000000', 'PID_ALTA_KD_X1000000',
    'PID_BAJA_KP_X1000000', 'PID_BAJA_KI_X1000000', 'PID_BAJA_KD_X1000000',
) + AB_CONFIGURACION
RESUMEN = ('PID_CALCULOS', 'PID_DT_MIN_US', 'PID_DT_MAX_US', 'PID_CALCULO_MAX_US', 'PID_OMITIDOS')


def leer_csv(ruta):
    with ruta.open(newline='', encoding='utf-8-sig') as archivo:
        return list(csv.DictReader(archivo))


def numero(texto):
    try:
        return float(texto)
    except (TypeError, ValueError):
        return math.nan


def epocas(filas, eventos=False):
    """Separa reinicios de reloj. RPM_INICIO lleva cero literal, no reinicia el reloj."""
    epoca, anterior = 0, None
    for fila in filas:
        t = numero(fila.get('tiempo_ms'))
        tipo = fila.get('tipo')
        if eventos and tipo == 'RPM_INICIO':
            continue
        if not math.isfinite(t) or t < 0:
            if anterior is not None:
                epoca += 1
                anterior = None
            yield epoca, fila
            continue
        # Un pulso del sensor puede registrarse unos milisegundos después de
        # eventos más recientes; eso no significa que se reinició la placa.
        if anterior is not None and t < anterior - 250:
            epoca += 1
            anterior = t
        else:
            anterior = max(anterior, t) if anterior is not None else t
        yield epoca, fila


@dataclass
class Ensayo:
    carpeta: Path
    archivo: str
    numero: int
    epoca: int
    inicio_ms: float
    fuente: str
    configuracion: dict = field(default_factory=dict)
    fin_ms: float | None = None
    final: str = 'SIN FINAL REGISTRADO'
    temporizacion: dict = field(default_factory=dict)
    filas: list = field(default_factory=list)
    transiciones: list = field(default_factory=list)

    @property
    def identidad(self):
        return (str(self.carpeta.resolve()), self.archivo, self.epoca, self.numero, self.inicio_ms)

    @property
    def etiqueta(self):
        p = self.configuracion.get('PID_PERIODO_US')
        periodo = f'{p / 1000:g} ms' if p else 'periodo sin registrar'
        return f'Ensayo {self.numero} · {periodo} · {self.archivo} · {self.final}'


def cargar_captura(carpeta):
    carpeta = resolver_carpeta_captura(carpeta)
    if not carpeta.is_dir():
        raise ValueError('Selecciona una carpeta de captura.')
    meta = carpeta / 'metadatos.json'
    metadatos = json.loads(meta.read_text(encoding='utf-8')) if meta.exists() else {}
    if not isinstance(metadatos, dict):
        raise ValueError('El archivo de metadatos no contiene un objeto de configuración.')
    fuente = metadatos.get('fuente', 'DESCONOCIDA')
    if fuente not in ('ESP32', 'SIMULACION'):
        fuente = 'DESCONOCIDA'
    resultado = []
    for eventos in sorted(carpeta.glob('eventos_*.csv')):
        diagnostico = carpeta / eventos.name.replace('eventos_', 'diagnostico_')
        if not diagnostico.exists():
            continue
        configuracion, activo, ensayos = {}, None, []
        for epoca, e in epocas(leer_csv(eventos), eventos=True):
            tipo = e.get('tipo', '')
            if tipo in CONFIGURACION:
                v = numero(e.get('valor'))
                if math.isfinite(v):
                    configuracion[tipo] = int(v)
                    if activo is not None:
                        activo.configuracion[tipo] = int(v)
            if tipo in RESUMEN and activo is not None:
                v = numero(e.get('valor'))
                if math.isfinite(v):
                    activo.temporizacion[tipo] = int(v)
            if tipo == 'PID_REGION_CAMBIO' and activo is not None:
                v = numero(e.get('valor'))
                t = numero(e.get('tiempo_ms'))
                if v in (0, 1) and math.isfinite(t):
                    activo.transiciones.append(dict(t_ms=t, alta=bool(v)))
            if tipo in ('ENSAYO_PID_INICIO', 'ENSAYO_FIJO_INICIO'):
                activo = None
                if tipo == 'ENSAYO_PID_INICIO':
                    # Duración y RPM inicial se emiten después del inicio de cada ensayo.
                    cfg = {k: v for k, v in configuracion.items()
                           if k not in ('ENSAYO_DURACION_MS', 'RPM_INICIAL_X100')}
                    activo = Ensayo(carpeta, eventos.name, int(e['valor']), epoca,
                                    float(e['tiempo_ms']), fuente, cfg)
                    ensayos.append(activo)
            elif activo is not None and (tipo.startswith(('ENSAYO_PID_FIN_', 'FALLO_')) or
                                         tipo in ('ENSAYO_CANCELADO', 'PID_FIN_NO_CONFIRMADO')):
                activo.fin_ms = float(e['tiempo_ms'])
                activo.final = tipo
                activo = None
        for epoca, d in epocas(leer_csv(diagnostico)):
            if d.get('modo') != 'PID':
                continue
            t = numero(d.get('tiempo_ms'))
            for ensayo in ensayos:
                if epoca != ensayo.epoca or t < ensayo.inicio_ms:
                    continue
                if ensayo.fin_ms is not None and t > ensayo.fin_ms:
                    continue
                # Si falta el final, limitar hasta el siguiente inicio.
                siguiente = next((x.inicio_ms for x in ensayos if x.epoca == epoca and x.inicio_ms > ensayo.inicio_ms), math.inf)
                if t >= siguiente:
                    continue
                tiempo = numero(d.get('tiempo_ensayo_ms')) / 1000
                if not math.isfinite(tiempo) or tiempo < 0:
                    continue
                rpm, referencia = numero(d.get('rpm_validada')), numero(d.get('referencia_rpm'))
                rechazada_pid = d.get('pid_estado') in {
                    'MEDICION_INVALIDA', 'ENTRADA_INVALIDA', 'TIEMPO_EXCEDIDO',
                    'ERROR_NUMERICO', 'SIN_CONFIGURAR',
                }
                valida = (d.get('estado_medicion') == 'RECIENTE' and not rechazada_pid
                          and math.isfinite(rpm) and math.isfinite(referencia))
                ensayo.filas.append(dict(t=tiempo, rpm=rpm if valida else math.nan,
                    referencia=referencia, valida=valida,
                    accion=numero(d.get('u_aplicada'))))
        for ensayo in ensayos:
            if ensayo.filas:
                if any(b['t'] <= a['t'] for a, b in zip(ensayo.filas, ensayo.filas[1:])):
                    raise ValueError('Hay tiempos repetidos o desordenados dentro de un ensayo PID.')
                resultado.append(ensayo)
    if not resultado:
        raise ValueError('La carpeta no contiene ensayos PID con diagnóstico utilizable.')
    return resultado


def comparar(a, b):
    if a.identidad == b.identidad:
        raise ValueError('Selecciona dos ensayos diferentes.')
    if {a.fuente, b.fuente} == {'ESP32', 'SIMULACION'}:
        raise ValueError('Compara dos capturas reales o dos simuladas, sin mezclarlas.')
    if a.fin_ms is None or b.fin_ms is None:
        raise ValueError('Cierra y completa ambos ensayos antes de compararlos.')
    duraciones = [e.configuracion.get('ENSAYO_DURACION_MS', math.nan) / 1000 for e in (a, b)]
    if not all(math.isfinite(d) and d > 0 for d in duraciones):
        raise ValueError('Falta registrar la duración de alguno de los ensayos.')
    inicio = max(0, a.filas[0]['t'], b.filas[0]['t'])
    fin = min(*duraciones, a.filas[-1]['t'], b.filas[-1]['t'])
    if fin <= inicio:
        raise ValueError('Los ensayos no tienen un tramo temporal común.')
    # Cuadrícula común de 100 ms. Buscar filas a <=55 ms, sin interpolar ni repetir filas.
    tiempos = [[f['t'] for f in e.filas] for e in (a, b)]
    usados = [set(), set()]
    errores = [[], []]
    cobertura = [0, 0]
    grafica = []
    total, pares = 0, 0
    primer_tick = math.ceil((inicio - 1e-9) * 10)
    ultimo_tick = math.floor((fin + 1e-9) * 10)
    for tick in range(primer_tick, ultimo_tick + 1):
        t = tick / 10
        fila = dict(t_pc_s=t)
        muestras = []
        for k, ensayo in enumerate((a, b)):
            i = bisect_left(tiempos[k], t)
            candidatos = [j for j in (i - 1, i) if 0 <= j < len(ensayo.filas) and j not in usados[k]]
            j = min(candidatos, key=lambda j: abs(tiempos[k][j] - t)) if candidatos else None
            dato = ensayo.filas[j] if j is not None and abs(tiempos[k][j] - t) <= .055 else None
            if dato is not None:
                usados[k].add(j)
            valida = dato is not None and dato['valida']
            cobertura[k] += int(valida)
            muestras.append(dato if valida else None)
            fila[f'rpm_{k}'] = dato['rpm'] if valida else math.nan
            fila[f'referencia_{k}'] = dato['referencia'] if dato is not None else math.nan
        total += 1
        if all(muestras):
            pares += 1
            for k in (0, 1):
                errores[k].append(muestras[k]['rpm'] - muestras[k]['referencia'])
        grafica.append(fila)
    if not pares:
        raise ValueError('No hay mediciones válidas coincidentes en el tramo común.')
    avisos = []
    claves = ('PID_KP_X1000000', 'PID_KI_X1000000', 'PID_KD_X1000000', 'REFERENCIA_TIPO',
              'REFERENCIA_FORMA_X1000', 'ENSAYO_DURACION_MS', 'MARCAS_POR_VUELTA',
              'MEDICION_INTERVALOS', 'MEDICION_VUELTA_COMPLETA', 'PID_ANGULO_MINIMO',
              'PID_ANGULO_LIBERADO', 'PID_ANTICIPACION', 'PID_MODELO_ANTICIPACION',
              'PID_PRECARGA_X1000000', 'PERFIL_INICIO_RPM')
    distintos = [k for k in claves if k in a.configuracion and k in b.configuracion
                 and a.configuracion[k] != b.configuracion[k]]
    if distintos:
        nombres = dict(PID_KP_X1000000='Kp', PID_KI_X1000000='Ki', PID_KD_X1000000='Kd',
                       REFERENCIA_TIPO='tipo de curva', REFERENCIA_FORMA_X1000='forma de curva',
                       ENSAYO_DURACION_MS='duración', MARCAS_POR_VUELTA='ventanas del disco',
                       MEDICION_INTERVALOS='intervalos de medición', MEDICION_VUELTA_COMPLETA='promedio de medición',
                       PID_ANGULO_MINIMO='límite del freno', PID_ANGULO_LIBERADO='liberación del freno',
                       PID_ANTICIPACION='anticipación', PID_MODELO_ANTICIPACION='modelo de anticipación',
                       PID_PRECARGA_X1000000='precarga', PERFIL_INICIO_RPM='perfil de velocidad')
        avisos.append('Cambian otras condiciones · ' + ', '.join(nombres[k] for k in distintos) + '.')
    if any(k not in e.configuracion for e in (a, b) for k in claves):
        avisos.append('Hay condiciones sin registrar. Revisa manualmente que el montaje y la configuración sean equivalentes.')
    if any(k in e.configuracion for e in (a, b) for k in AB_CONFIGURACION):
        diferentes_ab = [k for k in AB_CONFIGURACION if k in a.configuracion and k in b.configuracion
                         and a.configuracion[k] != b.configuracion[k]]
        if diferentes_ab:
            avisos.append('Cambian ajustes del antibloqueo · ' + ', '.join(k[7:].lower() for k in diferentes_ab) + '.')
        if any(k not in e.configuracion for e in (a, b) for k in AB_CONFIGURACION):
            avisos.append('La configuración del antibloqueo no está completa en ambas capturas.')
    rpm = [e.configuracion.get('RPM_INICIAL_X100', math.nan) / 100 for e in (a, b)]
    if all(math.isfinite(x) for x in rpm) and abs(rpm[0] - rpm[1]) > max(5, .01 * max(rpm)):
        avisos.append('Las velocidades iniciales difieren más de un 1 % o 5 RPM.')
    periodos = [e.configuracion.get('PID_PERIODO_US') for e in (a, b)]
    if None in periodos:
        avisos.append('Falta el periodo nominal en una captura antigua. No se deduce a partir del diagnóstico.')
    elif periodos[0] == periodos[1]:
        avisos.append('Ambos ensayos usan el mismo periodo nominal.')
    if a.fuente == 'DESCONOCIDA' or b.fuente == 'DESCONOCIDA':
        avisos.append('Falta identificar si alguna captura es real o simulada.')
    if any(e.final.startswith('FALLO_') or e.final in ('ENSAYO_CANCELADO', 'PID_FIN_NO_CONFIRMADO') for e in (a, b)):
        avisos.append('Algún ensayo terminó en fallo o cancelación. El resultado describe solo el tramo disponible.')
    metricas = [dict(mae=sum(abs(x) for x in es) / pares,
                     rmse=math.sqrt(sum(x*x for x in es) / pares),
                     cobertura=100 * n / total) for es, n in zip(errores, cobertura)]
    return dict(inicio_s=primer_tick / 10, fin_s=ultimo_tick / 10,
                muestras_comunes=pares, posiciones=total, cobertura_comun=100 * pares / total,
                metricas=metricas, grafica=grafica, avisos=avisos)
