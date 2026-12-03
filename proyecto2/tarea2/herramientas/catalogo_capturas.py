"""Resumen y nombres de las carpetas de captura a partir de sus eventos."""
from collections import Counter
import csv
from pathlib import Path
import re

from panel.referencias import CURVAS


FECHA = re.compile(r'(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})_\d{6}$')
FUENTES = {'reales': 'Real', 'simuladas': 'Simulada'}
MODOS = {'ENSAYO_PID_INICIO': 'PID', 'ENSAYO_FIJO_INICIO': 'ángulo fijo'}
NOMBRES_CURVA = {str(valor): nombre for nombre, valor in CURVAS.items()}


def carpetas_recientes(inicio):
    raiz = resolver_carpeta_captura(inicio)
    if any(raiz.glob('eventos_*.csv')):
        raiz = raiz.parent
    if raiz.name in FUENTES:
        raiz = raiz.parent
    directorios = [raiz, *(raiz / fuente for fuente in FUENTES)]
    carpetas = [ruta for directorio in directorios if directorio.is_dir()
                for ruta in directorio.iterdir()
                if ruta.is_dir() and any(ruta.glob('eventos_*.csv'))]

    def fecha(ruta):
        marca = FECHA.search(ruta.name)
        return marca.group() if marca else ''

    return sorted(carpetas, key=lambda ruta: (fecha(ruta), ruta.name), reverse=True)


def leer_eventos_csv(archivo):
    with archivo.open(encoding='utf-8-sig', newline='') as flujo:
        yield from csv.DictReader(flujo)


def condiciones_captura(carpeta):
    corridas = Counter()
    curvas, periodos, rpm_iniciales, angulos = set(), set(), set(), set()
    perturbaciones = liberaciones = 0

    for archivo in sorted(carpeta.glob('eventos_*.csv')):
        curva = periodo = modo = None
        for fila in leer_eventos_csv(archivo):
            tipo, valor = fila.get('tipo') or '', fila.get('valor')
            if tipo == 'REINICIO':
                curva = periodo = modo = None
            elif tipo == 'REFERENCIA_TIPO':
                curva = NOMBRES_CURVA.get(valor)
            elif tipo == 'PID_PERIODO_US':
                periodo = {'20000': '20 ms', '50000': '50 ms'}.get(valor)
            elif tipo in MODOS:
                modo = MODOS[tipo]
                corridas[modo] += 1
                if modo == 'PID' and curva:
                    curvas.add(curva)
                if modo == 'PID' and periodo:
                    periodos.add(periodo)
            elif tipo == 'RPM_INICIAL_X100' and modo and valor and valor.isdecimal():
                rpm_iniciales.add(round(int(valor) / 100))
            elif tipo == 'SERVO_CMD' and modo == 'ángulo fijo' and valor and valor.isdecimal():
                angulos.add(int(valor))
            elif tipo.startswith(('ENSAYO_FIN_', 'ENSAYO_PID_FIN_', 'FALLO_')) or tipo == 'ENSAYO_CANCELADO':
                modo = None
            elif tipo == 'PERT_INICIO':
                perturbaciones += 1
            elif tipo == 'AB_LIBERACION_INICIO':
                liberaciones += 1

    return dict(
        corridas=corridas, curvas=sorted(curvas), periodos=sorted(periodos),
        rpm_iniciales=sorted(rpm_iniciales), angulos=sorted(angulos),
        perturbaciones=perturbaciones, liberaciones=liberaciones,
    )


def resumen_captura(carpeta):
    fecha = FECHA.search(carpeta.name)
    partes = []
    if fecha:
        anio, mes, dia, hora, minuto, segundo = fecha.groups()
        partes.append(f'{dia}/{mes}/{anio} {hora}:{minuto}:{segundo}')
    if carpeta.parent.name in FUENTES:
        partes.append(FUENTES[carpeta.parent.name])
    try:
        datos = condiciones_captura(carpeta)
    except (OSError, UnicodeError, ValueError):
        return ' · '.join([*partes, 'Eventos ilegibles'])
    corridas = datos['corridas']
    partes.extend(f'{cantidad} {modo}' for modo, cantidad in corridas.items())
    if not corridas:
        partes.append('Sin inicios de ensayo registrados')
    partes.extend(datos['curvas'])
    partes.extend(datos['periodos'])
    if rpm_iniciales := datos['rpm_iniciales']:
        partes.append('RPM inicial: ' + ', '.join(map(str, sorted(rpm_iniciales))))
    if angulos := datos['angulos']:
        partes.append('Ángulos: ' + ', '.join(f'{angulo}°' for angulo in sorted(angulos)))
    if perturbaciones := datos['perturbaciones']:
        partes.append('Con perturbación' if perturbaciones == 1 else f'{perturbaciones} perturbaciones')
    if liberaciones := datos['liberaciones']:
        partes.append('1 liberación' if liberaciones == 1 else f'{liberaciones} liberaciones')
    return ' · '.join(partes)


def nombre_automatico(carpeta):
    datos = condiciones_captura(carpeta)
    corridas = datos['corridas']
    if not corridas:
        return f'sin-ensayos_{carpeta.name}'
    etiquetas = []
    for modo, etiqueta in (('PID', 'pid'), ('ángulo fijo', 'fijo')):
        if cantidad := corridas.get(modo):
            etiquetas.append(f'{etiqueta}-{cantidad}')
    etiquetas.extend(datos['curvas'])
    etiquetas.extend(periodo.replace(' ', '') for periodo in datos['periodos'])
    for clave, unidad in (('rpm_iniciales', 'rpm'), ('angulos', 'deg')):
        valores = datos[clave]
        if valores:
            rango = str(valores[0]) if len(valores) == 1 else f'{valores[0]}-{valores[-1]}'
            etiquetas.append(f'{rango}{unidad}')
    if datos['perturbaciones']:
        etiquetas.append('perturbacion')
    if datos['liberaciones']:
        etiquetas.append('liberacion')
    return f'{"-".join(etiquetas)}_{carpeta.name}'


def resolver_carpeta_captura(carpeta):
    """Localiza una captura conocida por su nombre provisional."""
    ruta = Path(carpeta)
    fecha = FECHA.fullmatch(ruta.name)
    if fecha and not ruta.exists():
        alternativas = [c for c in ruta.parent.glob(f'*_{ruta.name}') if c.is_dir()]
        if len(alternativas) == 1:
            return alternativas[0]
    return ruta
