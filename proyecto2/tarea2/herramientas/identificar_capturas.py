"""Revisión de ensayos fijos para identificación, sin ajustar modelos ni alterar CSV."""
from dataclasses import dataclass, field
import json
import math
from pathlib import Path

from comparar_capturas import leer_csv, numero
from catalogo_capturas import resolver_carpeta_captura


@dataclass
class RevisionEnsayo:
    carpeta: Path
    archivo: str
    numero: int
    epoca: int
    inicio_ms: float
    modo: str
    fuente: str
    configuracion: dict = field(default_factory=dict)
    fin_ms: float | None = None
    final: str = 'SIN FINAL REGISTRADO'
    angulo: float | None = None
    intervalos: list = field(default_factory=list)
    errores: list = field(default_factory=list)
    avisos: list = field(default_factory=list)
    seleccion: dict = field(default_factory=dict)
    identidad_guardada: tuple | None = None
    descartadas: int = 0
    repetidas: int = 0

    @property
    def utilizable(self):
        return not self.errores

    @property
    def identidad(self):
        if self.identidad_guardada is not None:
            return self.identidad_guardada
        return (str(self.carpeta.resolve()), self.archivo, self.epoca, self.inicio_ms, self.numero)


def _epocas(filas):
    """Ignora tiempos sin origen. Un retroceso real abre una época independiente."""
    epoca, anterior = 0, None
    for fila in filas:
        t = numero(fila.get('tiempo_ms'))
        if fila.get('tipo') == 'RPM_INICIO' or not math.isfinite(t) or t < 0:
            continue
        # Los eventos del sensor pueden llegar ligeramente fuera de orden.
        # Un retroceso pequeño no es un reinicio del reloj de la ESP32.
        if anterior is not None and t < anterior - 250:
            epoca += 1
            anterior = t
        else:
            anterior = max(anterior, t) if anterior is not None else t
        yield epoca, fila


def revisar_captura(carpeta, marcas_antiguas=None, banda=(150, 1300), inicio_minimo=.5):
    """Devuelve también ensayos rechazados con sus motivos. No infiere marcas antiguas."""
    carpeta = resolver_carpeta_captura(carpeta)
    if not (len(banda) == 2 and all(math.isfinite(x) for x in banda)
            and 0 <= banda[0] < banda[1] and math.isfinite(inicio_minimo) and inicio_minimo >= 0):
        raise ValueError('Revisa la banda de RPM y el inicio del tramo.')
    if marcas_antiguas is not None and marcas_antiguas not in (1, 2, 6):
        raise ValueError('Las marcas manuales deben ser 1, 2 o 6.')
    meta = carpeta / 'metadatos.json'
    datos_meta = json.loads(meta.read_text(encoding='utf-8')) if meta.exists() else {}
    if not isinstance(datos_meta, dict):
        raise ValueError('Los metadatos deben contener un objeto JSON.')
    fuente = datos_meta.get('fuente', 'DESCONOCIDA')
    if fuente not in ('ESP32', 'SIMULACION'):
        fuente = 'DESCONOCIDA'
    resultado = []
    claves = {'MARCAS_POR_VUELTA', 'MEDICION_INTERVALOS', 'MEDICION_VUELTA_COMPLETA'}
    for archivo in sorted(carpeta.glob('eventos_*.csv')):
        eventos = list(_epocas(leer_csv(archivo)))
        diagnostico = carpeta / archivo.name.replace('eventos_', 'diagnostico_')
        filas = list(_epocas(leer_csv(diagnostico))) if diagnostico.exists() else []
        cfg, epoca_cfg, activo = {}, None, None
        ensayos = []
        for epoca, e in eventos:
            tipo, t = e.get('tipo', ''), numero(e.get('tiempo_ms'))
            if epoca != epoca_cfg:
                cfg, activo, epoca_cfg = {}, None, epoca
            if tipo in claves:
                cfg[tipo] = numero(e.get('valor'))
            if tipo in ('ENSAYO_FIJO_INICIO', 'ENSAYO_PID_INICIO'):
                if activo is not None:
                    activo.errores.append('Comienza otro ensayo antes del cierre registrado.')
                n = numero(e.get('valor'))
                if not math.isfinite(n) or n != int(n):
                    raise ValueError('Hay un número de ensayo inválido en ' + archivo.name)
                activo = RevisionEnsayo(carpeta, archivo.name, int(n), epoca, t,
                    'FIJO' if tipo == 'ENSAYO_FIJO_INICIO' else 'PID', fuente, dict(cfg))
                ensayos.append(activo)
            elif activo is not None:
                if tipo in claves | {'RPM_INICIAL_X100', 'ENSAYO_DURACION_MS'}:
                    valor = numero(e.get('valor'))
                    if tipo in claves and tipo in activo.configuracion and activo.configuracion[tipo] != valor:
                        activo.errores.append('La configuración de medición cambia durante el ensayo.')
                    activo.configuracion[tipo] = valor
                if (tipo.startswith(('ENSAYO_FIN_', 'ENSAYO_PID_FIN_', 'FALLO_'))
                        or tipo in ('ENSAYO_CANCELADO', 'PID_FIN_NO_CONFIRMADO')):
                    activo.fin_ms, activo.final = t, tipo
                    activo = None
        for ensayo in ensayos:
            ensayo.seleccion = dict(banda_rpm=list(banda), inicio_minimo_s=inicio_minimo, marcas_antiguas=marcas_antiguas)
            _revisar(ensayo, eventos, filas, marcas_antiguas, banda, inicio_minimo)
            if not diagnostico.exists():
                ensayo.errores.append('Falta el archivo de diagnóstico asociado.')
            if eventos and filas and eventos[-1][0] != filas[-1][0]:
                ensayo.errores.append('Los reinicios del reloj no coinciden entre eventos y diagnóstico.')
            ensayo.errores = list(dict.fromkeys(ensayo.errores))
        resultado.extend(ensayos)
    if not resultado:
        raise ValueError('No hay inicios de ensayo registrados en esta carpeta.')
    return resultado


def _revisar(e, eventos, filas, marcas_manuales, banda, inicio_minimo):
    if e.modo != 'FIJO':
        e.errores.append('Es un ensayo PID. Esta versión requiere un ángulo fijo.')
    if e.fuente == 'DESCONOCIDA':
        e.errores.append('Falta identificar si la captura es real o simulada.')
    elif e.fuente == 'SIMULACION':
        e.avisos.append('Datos simulados. No caracterizan la maqueta física.')
    if e.fin_ms is None:
        e.errores.append('Falta el final del ensayo. Cierra la captura antes de usarla.')
    elif e.final not in ('ENSAYO_FIN_DURACION', 'ENSAYO_FIN_DURACION_SIN_SENAL'):
        e.errores.append('El ensayo terminó con fallo o cancelación.')
    if e.final.endswith('SIN_SENAL'):
        e.avisos.append('El final no confirma velocidad cero. Se conserva solo el tramo medido válido.')
    siguiente = min((numero(x['tiempo_ms']) for ep, x in eventos
        if ep == e.epoca and x.get('tipo') in ('ENSAYO_FIJO_INICIO', 'ENSAYO_PID_INICIO')
        and numero(x['tiempo_ms']) > e.inicio_ms), default=math.inf)
    fin = min(e.fin_ms if e.fin_ms is not None else math.inf, siguiente)
    tramo = [x for ep, x in eventos if ep == e.epoca and e.inicio_ms <= numero(x['tiempo_ms']) < fin]
    ultimo_diagnostico = max((numero(d['tiempo_ms']) for ep, d in filas
        if ep == e.epoca and e.inicio_ms <= numero(d['tiempo_ms']) < fin
        and d.get('modo') == e.modo), default=e.inicio_ms)
    servos = {numero(x.get('valor')) for x in tramo if x.get('tipo') == 'SERVO_CMD'
              and numero(x['tiempo_ms']) <= ultimo_diagnostico}
    if len(servos) == 1 and all(math.isfinite(x) for x in servos):
        e.angulo = next(iter(servos))
    else:
        e.errores.append('Falta una orden única de ángulo fijo durante el ensayo.')
    if any(x.get('tipo') == 'MOTOR_CMD' and numero(x.get('valor')) != 0 for x in tramo):
        e.errores.append('Hay una orden de encendido del motor durante el ensayo.')
    cfg = e.configuracion
    n0 = cfg.get('RPM_INICIAL_X100', math.nan)
    if not math.isfinite(n0) or n0 <= 0:
        e.errores.append('Falta una velocidad inicial válida.')
    duracion = cfg.get('ENSAYO_DURACION_MS', math.nan)
    if not math.isfinite(duracion) or duracion <= 0:
        e.errores.append('Falta una duración programada válida.')
    marcas = cfg.get('MARCAS_POR_VUELTA')
    if marcas is None:
        marcas = marcas_manuales
        if marcas is not None:
            e.avisos.append(f'La captura antigua no declara ventanas; se usaron {marcas} por vuelta.')
    intervalos = cfg.get('MEDICION_INTERVALOS', 1)
    cfg['marcas_efectivas'] = marcas
    cfg['intervalos_efectivos'] = intervalos
    if marcas not in (1, 2, 6) or intervalos not in (1, marcas):
        e.errores.append('Faltan marcas por vuelta o la ventana de medición es incompatible.')
        return
    if cfg.get('MEDICION_VUELTA_COMPLETA', 0) == 1 and intervalos != marcas:
        e.errores.append('La ventana declarada no corresponde a una vuelta completa.')
    if 'MEDICION_INTERVALOS' not in cfg:
        e.avisos.append('Formato antiguo sin ventana declarada. Se interpreta un intervalo entre marcas.')
    seleccion = [d for ep, d in filas if ep == e.epoca and e.inicio_ms <= numero(d['tiempo_ms']) < fin
                 and d.get('modo') == e.modo]
    anterior, visto, ultimo_fin, ultimo_pulso = None, {}, None, None
    for d in seleccion:
        t = (numero(d['tiempo_ms']) - e.inicio_ms) / 1000
        if anterior is not None:
            if t <= anterior:
                e.errores.append('Hay tiempos repetidos o desordenados en el diagnóstico.')
            elif t - anterior > .15:
                e.errores.append('Hay huecos de más de 150 ms en el diagnóstico.')
        anterior = t
        if numero(d.get('motor_encendido')) != 0 or numero(d.get('perdidos_cola')) != 0:
            e.errores.append('El diagnóstico registra motor encendido o pérdidas de cola.')
        rpm, periodo, edad = (numero(d.get(k)) for k in ('rpm_validada', 'periodo_us', 'antiguedad_us'))
        pulso = numero(d.get('pulsos_aceptados'))
        if (d.get('estado_medicion') != 'RECIENTE' or not all(math.isfinite(x) for x in (rpm, periodo, edad, pulso))
                or rpm <= 0 or periodo <= 0 or edad < 0 or pulso < 0 or pulso != int(pulso)):
            e.descartadas += 1
            continue
        tf = t - edad / 1e6
        ti = tf - periodo / 1e6
        if abs(rpm - 60000000 * intervalos / (periodo * marcas)) >= .02:
            e.errores.append('Las RPM no corresponden al periodo y a las marcas declaradas.')
            e.descartadas += 1
            continue
        if pulso in visto:
            previo = visto[pulso]
            if previo[0] != periodo or abs(previo[1] - tf) > .002:
                e.errores.append('Una misma medición aparece repetida con datos incoherentes.')
            e.repetidas += 1
            continue
        if ultimo_pulso is not None and pulso <= ultimo_pulso:
            e.errores.append('El contador de pulsos retrocede dentro del ensayo.')
        ultimo_pulso = pulso
        visto[pulso] = (periodo, tf)
        if ultimo_fin is not None and tf <= ultimo_fin:
            e.errores.append('Los intervalos del sensor no avanzan en el tiempo.')
        ultimo_fin = tf
        if not (banda[0] <= rpm <= banda[1] and ti >= inicio_minimo):
            e.descartadas += 1
            continue
        e.intervalos.append(dict(t_registro_s=t, rpm=rpm, periodo_s=periodo / 1e6,
            t_inicio_s=ti, t_fin_s=tf, t_centro_s=(ti + tf) / 2, pulsos_aceptados=int(pulso)))
    if len(e.intervalos) < 3:
        e.errores.append('Quedan menos de tres mediciones únicas dentro del tramo seleccionado.')
    e.avisos.append('La revisión comprueba el registro. La equivalencia del montaje debe verificarse físicamente.')
