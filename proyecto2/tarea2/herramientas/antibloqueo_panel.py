"""Configuración confirmada y lectura de eventos del antibloqueo."""
import csv
from pathlib import Path

MODOS = {0: 'Desactivado', 1: 'Solo observar', 2: 'Actuar'}
CAMPOS = {
    'modo': (0, 2, 1), 'ventana': (50, 1000, 200), 'tolerancia': (0, 1000, 25),
    'confirmacion': (1, 1000, 60), 'hueco': (1, 1000, 100), 'exceso': (1, 2000, 50),
    'minima': (0, 5000, 400), 'liberacion': (1, 2000, 100), 'aumento': (1, 10000, 1000),
}
ETIQUETAS = {
    'ventana': 'Observación · ms', 'tolerancia': 'Tolerancia temporal · ms',
    'confirmacion': 'Confirmación · ms', 'hueco': 'Hueco máximo · ms',
    'exceso': 'Exceso de caída · RPM', 'minima': 'Velocidad previa mínima · RPM',
    'liberacion': 'Liberación · ms', 'aumento': 'Aumento al regresar · acción/s',
}
MOTIVOS = {1: 'El exceso dejó de cumplirse', 2: 'Medición inválida o antigua',
           3: 'Sin frenado aplicado', 4: 'Hueco entre lecturas',
           5: 'El tiempo retrocedió', 6: 'Historial insuficiente'}


def validar(ajustes):
    if not isinstance(ajustes, dict) or set(ajustes) != set(CAMPOS):
        raise ValueError('Se requiere la configuración completa del antibloqueo.')
    for k, (a, b, _) in CAMPOS.items():
        if type(ajustes[k]) is not int or not a <= ajustes[k] <= b:
            raise ValueError('Valor fuera de rango para ' + k + '.')
    if ajustes['tolerancia'] > ajustes['ventana'] or ajustes['hueco'] > ajustes['ventana']:
        raise ValueError('La tolerancia y el hueco no pueden superar la observación.')
    return dict(ajustes)


def comandos(ajustes):
    a = validar(ajustes)
    return ['ab_editar', *['ab_' + k + str(a[k]) for k in CAMPOS], 'ab_aplicar']


class Confirmacion:
    """Acepta únicamente un bloque completo entre inicio y fin de versión 1."""
    def __init__(self):
        self.parcial = None

    def evento(self, tipo, valor):
        if tipo == 'AB_CFG_INICIO':
            self.parcial = {} if valor == 1 else None
        elif tipo == 'AB_CFG_FIN':
            parcial, self.parcial = self.parcial, None
            if valor == 1 and parcial is not None:
                try:
                    return validar(parcial)
                except ValueError:
                    pass
        elif tipo.startswith('AB_CFG_') and self.parcial is not None:
            clave = tipo[7:].lower()
            if clave not in CAMPOS or clave in self.parcial:
                self.parcial = None
            else:
                self.parcial[clave] = valor
        return None


def describir(tipo, valor):
    separadores = {'REINICIO': ('Reinicio del registro', 'Comienza otro tramo del reloj'),
        'ENSAYO_PID_INICIO': ('Inicio de ensayo PID', f'Ensayo {valor}'),
        'ENSAYO_CANCELADO': ('Ensayo cancelado', 'Se conserva la terminación registrada')}
    if tipo in separadores: return separadores[tipo]
    if tipo == 'PERT_MOMENTO_PCT': return 'Momento elegido para el pulso', f'{valor} % de la referencia'
    if tipo == 'PERT_INICIO_PROGRAMADO_MS': return 'Inicio programado del pulso', f'{valor} ms de ensayo'
    if tipo == 'PERT_INICIO_ENSAYO_MS': return 'Inicio real del pulso', f'{valor} ms de ensayo'
    if tipo == 'PERT_INICIO': return 'Inicio de perturbación', f'Orden inicial al servo · {valor}°'
    if tipo == 'PERT_FIN': return 'Fin de perturbación', f'{valor} ms'
    if tipo == 'PERT_INTERRUMPIDA': return 'Perturbación interrumpida', f'{valor} ms'
    if tipo == 'PERT_OMITIDA':
        motivo = {1: 'Antibloqueo con prioridad', 2: 'Sin margen para aumentar el freno',
                  3: 'Ensayo demasiado corto', 4: 'Fin del ensayo antes del pulso',
                  5: 'Medición no confiable'}
        return 'Perturbación omitida', motivo.get(valor, str(valor))
    if tipo == 'AB_OBS_MODO':
        return 'Modo del ensayo', MODOS.get(valor, 'Desconocido')
    if tipo == 'AB_OBS_CANDIDATO': return 'Candidato', f'{valor / 100:g} RPM de exceso'
    if tipo == 'AB_OBS_DETECCION': return 'Detección confirmada', f'{valor / 100:g} RPM de exceso'
    if tipo == 'AB_OBS_DESCARTE': return 'Candidato descartado', MOTIVOS.get(valor, str(valor))
    if tipo == 'AB_OBS_FIN_EPISODIO': return 'Fin de episodio', MOTIVOS.get(valor, str(valor))
    if tipo == 'AB_ACTUACION_OMITIDA':
        motivo = {1: 'Historial reciente insuficiente', 2: 'La caída reciente quedó por debajo del umbral',
                  3: 'El PID ya pide aflojar al menos lo mismo'}
        return 'Actuación omitida', motivo.get(valor, str(valor))
    nombres = {'AB_LIBERACION_INICIO': 'Inicio de liberación', 'AB_RETORNO_INICIO': 'Inicio del regreso',
               'AB_RETORNO_FIN': 'PID recupera el mando', 'AB_CFG_RECHAZADA': 'Configuración rechazada',
               'AB_I_LIMITE': 'Compensación limitada'}
    if tipo in nombres:
        detalle = ('No coincide con la orden enviada' if valor else 'Coincide con la orden enviada') if tipo == 'AB_I_LIMITE' else str(valor)
        detalle = {'AB_LIBERACION_INICIO': f'Orden al servo · {valor}°' if valor else 'Orden cero al freno',
            'AB_RETORNO_INICIO': 'Aumento gradual de la orden',
            'AB_RETORNO_FIN': 'La rampa alcanzó la orden del PID'}.get(tipo, detalle)
        return nombres[tipo], detalle
    if tipo.startswith('AB_CFG_'): return 'Configuración · ' + tipo[7:].lower(), str(valor)
    if tipo.endswith('_X1000000'): return tipo.removeprefix('AB_').removesuffix('_X1000000').replace('_', ' ').capitalize(), f'{valor / 1000000:g}'
    if tipo.endswith('_X1000'): return tipo.removeprefix('AB_').removesuffix('_X1000').replace('_', ' ').capitalize(), f'{valor / 1000:g}'
    if tipo.endswith('_X100'): return tipo.removeprefix('AB_').removesuffix('_X100').replace('_', ' ').capitalize(), f'{valor / 100:g} RPM'
    if tipo.endswith('_US'): return tipo.removeprefix('AB_').removesuffix('_US').replace('_', ' ').capitalize(), f'{valor / 1000:g} ms'
    return tipo, str(valor)


def leer_eventos(carpeta):
    """Lee sin alterar capturas. Mantiene archivo, orden y reinicios del reloj."""
    archivos = sorted(Path(carpeta).glob('eventos_*.csv'))
    if not archivos:
        raise ValueError('La carpeta no contiene archivos eventos_*.csv.')
    filas, omitidas = [], 0
    for archivo in archivos:
        inicio_candidato = None
        with archivo.open(encoding='utf-8-sig', newline='') as f:
            lector = csv.DictReader(f)
            if not {'tiempo_ms', 'tipo', 'valor'} <= set(lector.fieldnames or []):
                raise ValueError('Encabezado de eventos incompatible en ' + archivo.name)
            for fila in lector:
                tipo = fila.get('tipo', '') or ''
                if (tipo in ('REINICIO', 'ENSAYO_PID_INICIO', 'ENSAYO_FIJO_INICIO',
                             'ENSAYO_CANCELADO', 'PID_FIN_NO_CONFIRMADO', 'AB_OBS_MODO') or
                        tipo.startswith(('ENSAYO_PID_FIN_', 'FALLO_'))):
                    inicio_candidato = None
                if not tipo.startswith(('AB_', 'PERT_')) and tipo not in ('REINICIO', 'ENSAYO_PID_INICIO', 'ENSAYO_CANCELADO'):
                    continue
                try:
                    t, v = int(fila['tiempo_ms']), int(fila['valor'])
                except (ValueError, TypeError):
                    omitidas += 1
                    if tipo in ('AB_OBS_CANDIDATO', 'AB_OBS_DESCARTE', 'AB_OBS_DETECCION'):
                        inicio_candidato = None
                    continue
                duracion = None
                if tipo == 'AB_OBS_CANDIDATO':
                    inicio_candidato = t if t >= 0 else None
                elif tipo in ('AB_OBS_DESCARTE', 'AB_OBS_DETECCION'):
                    if inicio_candidato is not None and t >= inicio_candidato:
                        duracion = t - inicio_candidato
                    inicio_candidato = None
                titulo, detalle = describir(tipo, v)
                filas.append(dict(archivo=archivo.name, tiempo_ms=t, tipo=tipo, valor=v,
                                  titulo=titulo, detalle=detalle, duracion_candidato_ms=duracion))
    return filas, omitidas
