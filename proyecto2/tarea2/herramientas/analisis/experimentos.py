"""Criterio común FIJO/PID sobre CSV locales. Sin Qt, hardware ni escrituras."""
from dataclasses import dataclass, field
import json
from catalogo_capturas import resolver_carpeta_captura

import numpy as np

from comparar_capturas import leer_csv, numero, epocas


INICIOS = {'ENSAYO_FIJO_INICIO': 'FIJO', 'ENSAYO_PID_INICIO': 'PID'}
GANANCIAS = {'PID_KP_X1000000': 'kp', 'PID_KI_X1000000': 'ki', 'PID_KD_X1000000': 'kd'}


def es_fin(tipo):
    return (tipo.startswith(('ENSAYO_FIN_', 'ENSAYO_PID_FIN_', 'FALLO_'))
            or tipo in ('ENSAYO_CANCELADO', 'PID_FIN_NO_CONFIRMADO'))


@dataclass
class Corrida:
    archivo: str
    epoca: int
    numero: int
    tipo: str
    inicio_ms: float
    fuente: str
    n0: float = np.nan
    ganancias: dict = field(default_factory=dict)
    eventos: list = field(default_factory=list)
    filas: list = field(default_factory=list)
    fin_ms: float | None = None
    fin: str = 'SIN FINAL REGISTRADO'
    limite_ms: float = np.inf

    @property
    def angulos(self):
        return sorted({v for t, tipo, v in self.eventos if tipo == 'SERVO_CMD' and np.isfinite(v)
                       and t < min(self.fin_ms if self.fin_ms is not None else np.inf, self.limite_ms)})

    @property
    def configuracion(self):
        if self.tipo == 'FIJO':
            return 'FIJO ' + (' / '.join(f'{a:g}°' for a in self.angulos) or 'sin ángulo')
        return 'PID ' + ' / '.join(f'{k}={self.ganancias[k]:g}' if k in self.ganancias else f'{k}=?'
                                  for k in ('kp', 'ki', 'kd'))

    @property
    def identidad(self):
        return (self.archivo, self.epoca, self.inicio_ms, self.numero, self.tipo)


def leer_experimentos(carpeta):
    """Segmenta FIJO/PID sin filtros de Identificación ni de rechazo del PID.

    La RPM filtrada es rpm_validada, como f[3] de #DIAG en metricas_bloque.py.
    Se conserva tiempo_ensayo_ms; a falta de él, tiempo desde el evento de inicio.
    """
    carpeta = resolver_carpeta_captura(carpeta)
    if not carpeta.is_dir():
        raise ValueError('Selecciona una carpeta de captura existente.')
    ruta_meta = carpeta / 'metadatos.json'
    meta = json.loads(ruta_meta.read_text(encoding='utf-8')) if ruta_meta.exists() else {}
    if not isinstance(meta, dict):
        raise ValueError('Los metadatos deben contener un objeto JSON.')
    fuente = meta.get('fuente', 'DESCONOCIDA')
    resultado = []
    archivos = sorted(carpeta.glob('eventos_*.csv'), key=lambda p:
                      (0, int(p.stem.split('_')[-1])) if p.stem.split('_')[-1].isdigit() else (1, p.name))
    for archivo in archivos:
        ganancias, activo, epoca_anterior, corridas = {}, None, None, []
        for epoca, evento in epocas(leer_csv(archivo), eventos=True):
            t, tipo, valor = numero(evento.get('tiempo_ms')), evento.get('tipo', ''), numero(evento.get('valor'))
            if not np.isfinite(t) or t < 0:
                continue
            if epoca != epoca_anterior:
                ganancias, activo, epoca_anterior = {}, None, epoca
            if tipo in GANANCIAS and np.isfinite(valor):
                ganancias[GANANCIAS[tipo]] = valor / 1e6
                if activo is not None:
                    activo.ganancias = dict(ganancias)
            if tipo in INICIOS:
                if not np.isfinite(valor) or valor != int(valor):
                    raise ValueError(f'Número de ensayo inválido en {archivo.name}.')
                if corridas and corridas[-1].epoca == epoca:
                    corridas[-1].limite_ms = t
                activo = Corrida(archivo.name, epoca, int(valor), INICIOS[tipo], t, fuente,
                                 ganancias=dict(ganancias))
                corridas.append(activo)
            elif activo is not None:
                activo.eventos.append((t, tipo, valor))
                if tipo == 'RPM_INICIAL_X100' and np.isfinite(valor) and valor > 0:
                    activo.n0 = valor / 100
                if es_fin(tipo):
                    activo.fin_ms, activo.fin = t, tipo
                    activo = None
        ruta = carpeta / archivo.name.replace('eventos_', 'diagnostico_')
        por_epoca = {}
        for corrida in corridas:
            por_epoca.setdefault(corrida.epoca, []).append(corrida)
        # Un recorrido por diagnóstico; avanzar entre ensayos de la misma época.
        indices = {}
        for epoca, fila in epocas(leer_csv(ruta)) if ruta.exists() else []:
            t = numero(fila.get('tiempo_ms'))
            candidatos = por_epoca.get(epoca, [])
            i = indices.get(epoca, 0)
            while i+1 < len(candidatos) and t >= candidatos[i+1].inicio_ms:
                i += 1
            indices[epoca] = i
            if not candidatos:
                continue
            corrida = candidatos[i]
            if not (corrida.inicio_ms <= t < corrida.limite_ms
                    and (corrida.fin_ms is None or t < corrida.fin_ms)
                    and fila.get('modo') == corrida.tipo):
                continue
            segundos = numero(fila.get('tiempo_ensayo_ms')) / 1000
            if not np.isfinite(segundos):
                segundos = (t-corrida.inicio_ms)/1000
            if segundos < 0:
                continue
            corrida.filas.append(dict(t=segundos, rpm=numero(fila.get('rpm_validada')),
                                      u=numero(fila.get('u_aplicada'))))
        for corrida in corridas:
            tiempos = [f['t'] for f in corrida.filas]
            if any(b <= a for a, b in zip(tiempos, tiempos[1:])):
                raise ValueError(f'Tiempos repetidos o desordenados en {corrida.archivo}, ensayo {corrida.numero}.')
        resultado.extend(corridas)
    if not resultado:
        raise ValueError('No hay inicios de ensayo FIJO o PID en la captura.')
    return resultado


def referencia(t, n0, T=6):
    if T not in (6, 12):
        raise ValueError('La referencia común admite T = 6 o 12 s.')
    return np.maximum(0, n0*(1-np.asarray(t, dtype=float)/T))


def evaluar(corrida, T=6):
    t = np.array([f['t'] for f in corrida.filas])
    rpm = np.array([f['rpm'] for f in corrida.filas])
    u = np.array([f['u'] for f in corrida.filas])
    r = referencia(t, corrida.n0, T)
    validas = np.isfinite(t) & np.isfinite(rpm) & (rpm >= 0) & (t >= 0)
    seleccion = validas & np.isfinite(r) & (r > 300)
    error = rpm[seleccion]-r[seleccion]
    ts = t[seleccion]
    resultado = dict(t=t, rpm=rpm, r=r, u=u, validas=validas, seleccion=seleccion,
                     muestras=len(error), rmse=None, iae=None, porcentaje=None, sesgo=None,
                     saturacion=None, cumple=None, ultima=float(np.max(t[validas])) if validas.any() else None)
    if len(error):
        porcentaje = float(np.mean(100*np.abs(error)/r[seleccion]))
        resultado.update(rmse=float(np.sqrt(np.mean(error**2))),
                         iae=float(np.sum(np.abs(error)*np.diff(ts, prepend=ts[0]))),
                         porcentaje=porcentaje, sesgo=float(np.mean(error)), cumple=porcentaje < 3)
        if corrida.tipo == 'PID' and np.isfinite(u[seleccion]).all():
            resultado['saturacion'] = float(100*np.mean(u[seleccion] >= .999))
    servo = [v for _, tipo, v in corrida.eventos if tipo == 'SERVO_CMD' and np.isfinite(v)]
    resultado['servo'] = float(np.sum(np.abs(np.diff(servo)))) if servo and corrida.tipo == 'PID' else None
    # Son eventos individuales (valor = periodo/RPM), no contadores acumulados.
    for clave, nombres in (('rechazados', {'MEDICION_PULSO_RECHAZADO', 'PULSO_RECHAZADO'}),
                           ('fusionados', {'MEDICION_PULSO_FUSIONADO', 'PULSO_FUSIONADO'})):
        cantidad = sum(tipo in nombres for _, tipo, _ in corrida.eventos)
        resultado[clave] = cantidad if cantidad else None
    return resultado


def perfil(n0):
    if not np.isfinite(n0):
        return 'sin n0'
    cercano = min((1100, 1300), key=lambda n: abs(n0-n))
    return f'~{cercano} RPM' if abs(n0-cercano) <= 100 else f'{n0:.0f} RPM (otro)'


def agrupar(corridas, resultados):
    grupos = {}
    for corrida, resultado in zip(corridas, resultados):
        clave = (perfil(corrida.n0), corrida.configuracion)
        grupos.setdefault(clave, []).append(resultado)
    salida = []
    for (velocidad, configuracion), datos in grupos.items():
        resumen = dict(perfil=velocidad, configuracion=configuracion, n=len(datos),
                       evaluables=sum(d['muestras'] > 0 for d in datos),
                       cumplen=sum(d['cumple'] is True for d in datos))
        for clave in ('rmse', 'iae', 'porcentaje', 'ultima'):
            valores = [d[clave] for d in datos if d[clave] is not None]
            resumen[clave] = (float(np.mean(valores)), float(np.std(valores, ddof=1)) if len(valores) > 1 else None) if valores else (None, None)
        salida.append(resumen)
    mejoras = []
    for velocidad in dict.fromkeys(perfil(c.n0) for c in corridas):
        medias = {}
        for tipo in ('FIJO', 'PID'):
            valores = [r['rmse'] for c, r in zip(corridas, resultados)
                       if perfil(c.n0) == velocidad and c.tipo == tipo and r['rmse'] is not None]
            medias[tipo] = float(np.mean(valores)) if valores else None
        fijo, pid = medias['FIJO'], medias['PID']
        factor = fijo/pid if pid is not None and pid > 0 and fijo is not None else (
            np.inf if pid == 0 and fijo is not None and fijo > 0 else None)
        mejoras.append((velocidad, factor))
    return salida, mejoras
