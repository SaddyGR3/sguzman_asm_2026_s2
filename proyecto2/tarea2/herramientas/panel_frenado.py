#!/usr/bin/env python3
"""Banco de frenado con modos panel y terminal. El modo predeterminado abre el panel.

Python 3.10 o posterior. Solo el modo ESP32 requiere pyserial. La simulacion
requiere g++ y compila el PID y la conversion angular reales en una carpeta temporal.
No sube firmware; permite ajustar ganancias por comandos entre ensayos. El servidor escucha solo en 127.0.0.1.
"""
from __future__ import annotations
import argparse
from collections import deque
import csv
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import queue
import re
import secrets
import sys
import threading
import time
import webbrowser
from zoneinfo import ZoneInfo

from catalogo_capturas import nombre_automatico
from registrar_ensayo import Registro, ENCABEZADO, ENCABEZADO_DIAGNOSTICO
from panel.simulacion import Simulacion
from panel.referencias import CURVAS
from panel.presentacion import velocidad_para_pantalla
from ronda_periodos import RondaPeriodos
from ronda_regiones import RondaRegiones, CAMPOS_REGIONES
from antibloqueo_panel import Confirmacion, comandos as comandos_ab, validar as validar_ab, describir as describir_ab, CAMPOS as CAMPOS_AB
from ronda_identificacion import RondaIdentificacion

def ahora():
    return datetime.now(ZoneInfo('America/Costa_Rica'))


RAIZ = Path(__file__).resolve().parent
FIRMWARE = RAIZ.parents[1] / 'firmware' / 'freno abs'


def limpiar(objeto):
    if isinstance(objeto, float) and not math.isfinite(objeto): return None
    if isinstance(objeto, dict): return {k:limpiar(v) for k,v in objeto.items()}
    if isinstance(objeto, (list,tuple,deque)): return [limpiar(v) for v in objeto]
    return objeto


def validar_comando(comando):
    if not isinstance(comando,str): raise ValueError('Comando invalido')
    if comando in {'preparar','pid','cancelar','estado','v','?','motor_off','motor_on',
                   '90','+','-','c','f','m','r','s','0','sensor_on','sensor_off','auto_preparar','auto_pid','ganancias','perfil','perfil_1300','perfil_1100','periodo_pid','periodo20','periodo50',
                   'regiones','region_on','region_off'}: return comando
    if comando == 'pert_off':
        return comando
    pulso = re.fullmatch(r'pert([0-9]{2,3}),([0-9]{2})(?:,([0-9]{1,3}))?', comando)
    if (pulso and 50 <= int(pulso[1]) <= 500 and 10 <= int(pulso[2]) <= 50
            and (pulso[3] is None or int(pulso[3]) <= 100)):
        return comando
    if comando in {'antibloqueo', 'ab_editar', 'ab_aplicar', 'ab_descartar'}: return comando
    if isinstance(comando, str) and comando.startswith('ab_'):
        for clave, (menor, mayor, _) in CAMPOS_AB.items():
            m = re.fullmatch('ab_' + clave + r'(\d+)', comando)
            if m and menor <= int(m[1]) <= mayor:
                return comando
    if comando in {'curva_'+c for c in CURVAS}: return comando
    ganancia = re.fullmatch(r'(kp|ki|kd)([+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)', comando)
    if ganancia:
        valor = float(ganancia[2])
        if math.isfinite(valor) and 0 <= valor <= {'kp': .1, 'ki': .1, 'kd': .01}[ganancia[1]]:
            return comando
    region_ganancia = re.fullmatch(r'(alta|baja)_(kp|ki|kd)([+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)', comando)
    if region_ganancia:
        valor = float(region_ganancia[3])
        if math.isfinite(valor) and 0 <= valor <= {'kp': .1, 'ki': .1, 'kd': .01}[region_ganancia[2]]:
            return comando
    region_limite = re.fullmatch(r'region_(umbral|banda)(\d+)', comando)
    if region_limite:
        valor = int(region_limite[2])
        if (region_limite[1] == 'umbral' and 200 <= valor <= 1200) or (
                region_limite[1] == 'banda' and 10 <= valor <= 200):
            return comando
    patron = re.fullmatch(r'(g|p|fijo|auto_fijo|tiempo)(\d+)',comando)
    if patron:
        tipo,numero=patron[1],int(patron[2])
        limites={'g':(0,90),'p':(1,10),'fijo':(25,45),'auto_fijo':(25,45),'tiempo':(100,30000)}
        if limites[tipo][0]<=numero<=limites[tipo][1]: return comando
    raise ValueError('Comando o valor fuera del rango permitido')


class DestinoCSV:
    """Recibe solo filas validadas por el capturador existente."""
    def __init__(self,archivo,tipo,panel): self.archivo,self.tipo,self.panel=archivo,tipo,panel
    def write(self,texto):
        self.archivo.write(texto)
        fila=next(csv.reader([texto]))
        if fila and fila[0]!='tiempo_ms': self.panel.fila(self.tipo,fila)
        return len(texto)
    def flush(self): self.archivo.flush()


class Banco:
    def __init__(self,salida):
        self.salida=Path(salida)
        self.lock=threading.RLock()
        self.operacion=threading.Lock()
        self.historia=deque(maxlen=3000)
        self.marcas_grafica = deque(maxlen=3000)
        self.tramo_pid = None
        self.eventos=deque(maxlen=160)
        self.ultimo={}
        self.ensayo_error=None
        self.resumen_ensayo=None
        self.fuente='SIN CONEXION'
        self.curva='lineal'
        self.marcas_por_vuelta=None
        self.intervalos_medicion=None
        self.ganancias_pid={}
        self.confirmaciones_ganancias_pid={}
        self.regiones_pid={}
        self.confirmaciones_regiones_pid={}
        self.perfil_inicio_rpm=None
        self.confirmacion_perfil=None
        self.antibloqueo = None
        self.confirmacion_antibloqueo = None
        self._bloque_ab = Confirmacion()
        self.pert_armada = None
        self.pert_momento = None
        self.pert_rechazada = False
        self.pert_pendiente = None
        self.ab_pendiente = None
        self.ab_error = ''
        self.ab_resumen = dict(detecciones=0, liberaciones=0, fase='Sin ensayo')
        self.periodo_pid_us=None
        self.confirmacion_periodo_pid=None
        self.estado='DESCONECTADO'
        self.error=''
        self.carpeta=''
        self.recibido=None
        self.diagnosticado=None
        self.rpm_csv=None
        self.inicio=time.monotonic()
        self.detener=threading.Event()
        self.ordenes=queue.Queue(maxsize=64)
        self.hilo=None
        self.angulo=None
        self.simulador=None
        self.salida_terminal=queue.Queue(maxsize=1024)
        self.salida_terminal_perdida=0
        self.secuencia=0
        self.sensor=dict(activo=False,nivel=None,perdidos=0,cambios=deque(maxlen=12))
        self.cancelacion_ronda_pendiente=False
        self.ronda=RondaPeriodos(self._enviar_ronda,self._guardar_ronda)
        self.identificacion=RondaIdentificacion(self._enviar_ronda,self._guardar_ronda)
        self.ronda_regiones = RondaRegiones(self._enviar_ronda, self._guardar_ronda)

    def _enviar_ronda(self, comando):
        if comando == 'cancelar':
            self.cancelacion_ronda_pendiente = True
            while True:
                try: self.ordenes.get_nowait()
                except queue.Empty: break
        self.ordenes.put_nowait(comando)

    def _rondas(self):
        return self.ronda, self.identificacion, self.ronda_regiones

    def _ronda_activa(self):
        return any(ronda.activa for ronda in self._rondas())

    def _abortar_rondas(self, motivo):
        for ronda in self._rondas():
            ronda.abortar(motivo)

    def _guardar_ronda(self, estado):
        prefijo = f"ronda_{estado.get('tipo', 'periodos')}_"
        ruta = Path(self.carpeta) / (prefijo + estado['id'] + '.json')
        temporal = ruta.with_suffix('.tmp')
        temporal.write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding='utf-8')
        temporal.replace(ruta)

    def configurar_antibloqueo(self, ajustes):
        lote = comandos_ab(ajustes)
        with self.lock:
            if (self.fuente != 'ESP32' or not self.hilo or not self.hilo.is_alive() or self.detener.is_set()):
                raise ValueError('Conecta la ESP32 para configurar el antibloqueo.')
            if self._ronda_activa() or self.ultimo.get('modo') in ('PREPARACION', 'DESCENSO_LIBRE', 'FIJO', 'PID'):
                raise ValueError('Configura el antibloqueo entre ensayos.')
            if self.ab_pendiente or not self.ordenes.empty():
                raise ValueError('Espera las confirmaciones de las órdenes pendientes.')
            # Ningun otro productor de ordenes puede intercalar comandos durante este lote.
            self.ab_pendiente = dict(ajustes=dict(ajustes), inicio=time.monotonic())
            self.ab_error = ''
            self._bloque_ab = Confirmacion()
            for comando in lote:
                self.ordenes.put_nowait(comando)
            self.evento('Configuración de antibloqueo enviada · esperando confirmación completa')

    def _evento_antibloqueo(self, fila):
        try:
            valor = int(fila[2])
        except (ValueError, TypeError, IndexError):
            self._bloque_ab = Confirmacion()
            return
        tipo = fila[1]
        if tipo == 'REINICIO':
            self.antibloqueo = self.confirmacion_antibloqueo = None
            self._bloque_ab = Confirmacion()
            self.ab_error = 'La ESP32 se reinició durante la configuración.' if self.ab_pendiente else ''
            self.ab_pendiente = None
            self.ab_resumen = dict(detecciones=0, liberaciones=0, fase='Sin ensayo')
        ajustes = self._bloque_ab.evento(tipo, valor)
        if ajustes is not None:
            self.antibloqueo = ajustes
            self.confirmacion_antibloqueo = self.secuencia + 1
            if self.ab_pendiente:
                self.ab_error = '' if ajustes == self.ab_pendiente['ajustes'] else 'La ESP32 confirmó valores distintos de los enviados. Consulta o vuelve a enviar.'
                self.ab_pendiente = None
            else:
                self.ab_error = ''
        if tipo == 'AB_CFG_RECHAZADA':
            self.ab_error = 'La ESP32 rechazó la configuración del antibloqueo.'
            self.ab_pendiente = None
        if tipo == 'ENSAYO_PID_INICIO':
            modo_ab = (self.antibloqueo or {}).get('modo')
            self.ab_resumen = dict(detecciones=0, liberaciones=0, fase={0: 'PID sin antibloqueo', 1: 'Observando'}.get(modo_ab, 'Seguimiento'))
        if tipo == 'AB_OBS_DETECCION': self.ab_resumen['detecciones'] += 1
        if tipo == 'AB_LIBERACION_INICIO': self.ab_resumen['liberaciones'] += 1
        fases = {'AB_LIBERACION_INICIO': 'Liberando', 'AB_RETORNO_INICIO': 'Regreso limitado',
                 'AB_RETORNO_FIN': 'PID con el mando', 'ENSAYO_CANCELADO': 'Cancelado'}
        if tipo in fases: self.ab_resumen['fase'] = fases[tipo]
        if tipo.startswith(('ENSAYO_PID_FIN_', 'FALLO_')) or tipo == 'PID_FIN_NO_CONFIRMADO':
            self.ab_resumen['fase'] = 'Ensayo terminado'
        if tipo in ('AB_OBS_CANDIDATO', 'AB_OBS_DETECCION', 'AB_OBS_DESCARTE', 'AB_OBS_FIN_EPISODIO',
                    'AB_LIBERACION_INICIO', 'AB_RETORNO_INICIO', 'AB_RETORNO_FIN', 'AB_I_LIMITE',
                    'AB_ACTUACION_OMITIDA'):
            titulo, detalle = describir_ab(tipo, valor)
            self.ab_resumen['ultimo'] = titulo + ' · ' + detalle

    def _configuracion_ronda_pid(self, opciones):
        if self.pert_armada or self.pert_pendiente is not None or self.pert_rechazada:
            raise ValueError('Desarma la perturbación antes de la ronda PID.')
        if self.ab_pendiente or self.ab_error:
            raise ValueError('Confirma la configuración del antibloqueo antes de iniciar una ronda.')
        if self._ronda_activa():
            raise ValueError('Ya hay una ronda en curso.')
        if (self.fuente != 'ESP32' or not self.hilo or not self.hilo.is_alive()
                or self.detener.is_set()):
            raise ValueError('Conecta la ESP32 para ejecutar la ronda.')
        if (self.diagnosticado is None or time.monotonic() - self.diagnosticado > 1
                or self.ultimo.get('modo') not in ('REPOSO', 'FINALIZADO', 'CANCELADO')
                or self.ultimo.get('motor_encendido') != 0 or self.sensor.get('activo')):
            raise ValueError('La ronda requiere diagnóstico reciente, ensayo detenido, motor apagado y diagnóstico GPIO desactivado.')
        if not self.ordenes.empty():
            raise ValueError('Hay órdenes pendientes. Espera sus confirmaciones antes de iniciar la ronda.')
        if self.periodo_pid_us not in (20000, 50000) or self.perfil_inicio_rpm not in (1100, 1300):
            raise ValueError('Espera la confirmación de periodo y perfil de la ESP32.')
        if set(self.ganancias_pid) != {'kp', 'ki', 'kd'}:
            raise ValueError('Espera la confirmación de las tres ganancias PID.')
        if not any(self.ganancias_pid.values()):
            raise ValueError('Se necesitan ganancias PID activas para la ronda.')
        c = dict(self.ganancias_pid, perfil_rpm=self.perfil_inicio_rpm,
                 curva=opciones.get('curva'), duracion_ms=opciones.get('duracion_ms'),
                 antibloqueo=self.antibloqueo)
        if c['curva'] not in ('lineal', 'exponencial') or type(c['duracion_ms']) is not int or not 1000 <= c['duracion_ms'] <= 30000:
            raise ValueError('Selecciona una curva física y una duración de 1 a 30 segundos.')
        return c

    def iniciar_ronda(self, opciones):
        with self.lock:
            c = self._configuracion_ronda_pid(opciones)
            if self.regiones_pid.get('modo') == 1:
                raise ValueError('La ronda de periodos requiere region_off antes de iniciar.')
            self.ronda.iniciar(ahora().strftime('%Y%m%d_%H%M%S_%f'), c)
            if not self.ronda.activa:
                raise OSError(self.ronda.motivo)
            self.evento('Ronda iniciada · 20 ms y después 50 ms')

    def iniciar_ronda_regiones(self, opciones):
        with self.lock:
            config = self._configuracion_ronda_pid(opciones)
            regiones = self.regiones_pid
            if regiones.get('modo') not in (0, 1) or any(k not in regiones for k in CAMPOS_REGIONES):
                raise ValueError('Espera la confirmación de los parámetros de ambas regiones.')
            for zona in ('alta', 'baja'):
                if not any(regiones[f'{zona}_{ganancia}'] > 0 for ganancia in ('kp', 'ki', 'kd')):
                    raise ValueError('Configura al menos una ganancia positiva en cada región.')
            if (self.antibloqueo or {}).get('modo') not in (0, 1):
                raise ValueError('Confirma el antibloqueo en Desactivado o Solo observar para comparar las ganancias.')
            config.update(periodo_ms=self.periodo_pid_us // 1000, regiones=dict(regiones))
            self.ronda_regiones.iniciar(ahora().strftime('%Y%m%d_%H%M%S_%f'), config)
            if not self.ronda_regiones.activa:
                raise OSError(self.ronda_regiones.motivo)
            self.evento('Ronda de ganancias iniciada · tres pares fijo y regional')

    def iniciar_identificacion(self, opciones):
        with self.lock:
            if self.ab_pendiente or self.ab_error:
                raise ValueError('Confirma la configuración del antibloqueo antes de iniciar una ronda.')
            if self._ronda_activa():
                raise ValueError('Ya hay una ronda en curso.')
            if (self.fuente != 'ESP32' or not self.hilo or not self.hilo.is_alive()
                    or self.detener.is_set()):
                raise ValueError('Conecta la ESP32 para ejecutar la ronda de identificación.')
            if (self.diagnosticado is None or time.monotonic() - self.diagnosticado > 1
                    or self.ultimo.get('modo') not in ('REPOSO', 'FINALIZADO', 'CANCELADO')
                    or self.ultimo.get('motor_encendido') != 0 or self.sensor.get('activo')):
                raise ValueError('Se necesita diagnóstico reciente, ensayo detenido, motor apagado y diagnóstico GPIO desactivado.')
            if not self.ordenes.empty():
                raise ValueError('Hay órdenes pendientes. Espera antes de iniciar la ronda.')
            c = {k: opciones.get(k) for k in ('duracion_libre_ms', 'duracion_freno_ms', 'angulo_freno', 'perfil_rpm')}
            if any(type(c[k]) is not int or not 1000 <= c[k] <= 30000 for k in ('duracion_libre_ms', 'duracion_freno_ms')):
                raise ValueError('Las duraciones deben estar entre 1 y 30 segundos.')
            if type(c['angulo_freno']) is not int or not 32 <= c['angulo_freno'] <= 44:
                raise ValueError('El ángulo fijo de esta ronda debe estar entre 32 y 44 grados.')
            if c['perfil_rpm'] not in (1100, 1300):
                raise ValueError('Selecciona un perfil de 1100 o 1300 RPM.')
            self.identificacion.iniciar(ahora().strftime('%Y%m%d_%H%M%S_%f'), c)
            if not self.identificacion.activa:
                raise OSError(self.identificacion.motivo)
            self.evento('Ronda de identificación iniciada · tres corridas libres y tres con freno fijo')

    def publicar_terminal(self,texto):
        try: self.salida_terminal.put_nowait(str(texto))
        except queue.Full:
            with self.lock: self.salida_terminal_perdida+=1

    def evento(self,texto):
        with self.lock:
            self.secuencia+=1
            self.eventos.append(dict(id=self.secuencia,hora=ahora().strftime('%H.%M.%S'),texto=str(texto)))
        self.publicar_terminal(texto)

    def _evento_ensayo(self, nombre, numero):
        if nombre in ('ENSAYO_PID_INICIO', 'ENSAYO_FIJO_INICIO'):
            self.ensayo_error = dict(modo='PID' if nombre == 'ENSAYO_PID_INICIO' else 'FIJO',
                numero=int(numero), muestras=0, cuadrados=0.0, absolutos=0.0, porcentajes=0.0)
            self.resumen_ensayo = None
        elif self.ensayo_error is not None and (
                nombre.startswith(('ENSAYO_PID_FIN_', 'ENSAYO_FIN_', 'FALLO_')) or
                nombre in ('ENSAYO_CANCELADO', 'PID_FIN_NO_CONFIRMADO')):
            ensayo = self.ensayo_error
            n = ensayo['muestras']
            rmse = math.sqrt(ensayo['cuadrados'] / n) if n else None
            mae = ensayo['absolutos'] / n if n else None
            porcentaje = ensayo['porcentajes'] / n if n else None
            identidad = f"ensayo {ensayo['modo']} #{ensayo['numero']}"
            texto = f'{porcentaje:.1f} %' if n else '—'
            detalle = f'error promedio · {identidad}'
            self.resumen_ensayo = dict(modo=ensayo['modo'], numero=ensayo['numero'], muestras=n,
                rmse=rmse, mae=mae, porcentaje=porcentaje, texto=texto, detalle=detalle)
            self.ensayo_error = None
            rmse_texto = f'{rmse:.1f} RPM' if n else '— RPM'
            self.evento(f'{identidad} · error promedio {texto} · RMSE {rmse_texto}' +
                ('' if n else ' · sin muestras válidas'))

    def _acumular_error(self, d):
        ensayo = self.ensayo_error
        if ensayo is None or d.get('modo') != ensayo['modo'] or d.get('estado_medicion') != 'RECIENTE':
            return
        error, referencia, rpm = (d.get(k, math.nan) for k in ('error_rpm', 'referencia_rpm', 'rpm_validada'))
        if all(math.isfinite(v) for v in (error, referencia, rpm)) and referencia > 300:
            ensayo['muestras'] += 1
            ensayo['cuadrados'] += error * error
            ensayo['absolutos'] += abs(error)
            ensayo['porcentajes'] += abs(error) / referencia * 100

    def fila(self,tipo,fila):
        with self.lock:
            self.recibido=time.monotonic()
            if tipo=='eventos':
                self._evento_antibloqueo(fila)
                if fila[1] == 'ENSAYO_PID_INICIO':
                    self.tramo_pid = self.secuencia + 1
                elif fila[1] in ('REINICIO', 'ENSAYO_FIJO_INICIO', 'ENSAYO_CANCELADO', 'PID_FIN_NO_CONFIRMADO') or fila[1].startswith(('ENSAYO_PID_FIN_', 'FALLO_')):
                    self.tramo_pid = None
                elif fila[1] in ('AB_OBS_CANDIDATO', 'PERT_INICIO') and self.tramo_pid is not None:
                    try:
                        instante = int(fila[0])
                        valor = int(fila[2])
                    except (ValueError, TypeError):
                        pass
                    else:
                        if instante >= 0:
                            self.marcas_grafica.append(dict(tipo=fila[1], valor=valor,
                                tiempo_ms=instante, tramo_pid=self.tramo_pid))
                if fila[1] == 'PERT_MOMENTO_PCT' and fila[2].isdigit() and int(fila[2]) <= 100:
                    self.pert_momento = int(fila[2])
                elif fila[1] in ('PERT_ARMADA', 'PERT_CONFIGURADA') and fila[2] in ('0', '1'):
                    self.pert_armada = fila[2] == '1'
                    if not self.pert_armada:
                        self.pert_momento = None
                    if fila[1] == 'PERT_CONFIGURADA':
                        self.pert_pendiente = None
                        self.pert_rechazada = False
                elif fila[1] == 'PERT_RECHAZADA':
                    self.pert_pendiente = None
                    self.pert_rechazada = True
                elif fila[1] == 'REINICIO':
                    self.pert_armada = self.pert_pendiente = self.pert_momento = None
                    self.pert_rechazada = False
                if len(fila) >= 3 and fila[1] in ('PID_KP_X1000000','PID_KI_X1000000','PID_KD_X1000000'):
                    try:
                        valor = int(fila[2]) / 1000000
                        clave = fila[1].split('_')[1].lower()
                        if 0 <= valor <= {'kp': .1, 'ki': .1, 'kd': .01}[clave]:
                            self.ganancias_pid[clave] = valor
                            # Identifica cada confirmacion, aunque repita el mismo valor.
                            self.confirmaciones_ganancias_pid[clave] = self.secuencia + 1
                    except ValueError:
                        pass
                if len(fila) >= 3 and fila[1] == 'PID_PERIODO_US':
                    try:
                        valor = int(fila[2])
                        if valor in (20000, 50000):
                            self.periodo_pid_us = valor
                            self.confirmacion_periodo_pid = self.secuencia + 1
                    except ValueError:
                        pass
                eventos_region = {'PID_REGION_MODO': 'modo', 'PID_REGION_UMBRAL_RPM': 'umbral_rpm',
                                  'PID_REGION_BANDA_RPM': 'banda_rpm', 'PID_REGION_CAMBIO': 'activa'}
                if len(fila) >= 3 and fila[1] in eventos_region:
                    try:
                        clave = eventos_region[fila[1]]
                        self.regiones_pid[clave] = int(fila[2])
                        self.confirmaciones_regiones_pid[clave] = self.secuencia + 1
                    except ValueError:
                        pass
                for zona in ('ALTA', 'BAJA'):
                    for clave in ('KP', 'KI', 'KD'):
                        if len(fila) >= 3 and fila[1] == f'PID_{zona}_{clave}_X1000000':
                            try:
                                nombre = f'{zona.lower()}_{clave.lower()}'
                                self.regiones_pid[nombre] = int(fila[2]) / 1000000
                                self.confirmaciones_regiones_pid[nombre] = self.secuencia + 1
                            except ValueError:
                                pass
                if len(fila) >= 3 and fila[1] == 'PERFIL_INICIO_RPM':
                    try:
                        valor = int(fila[2])
                        if valor in (1100, 1300):
                            self.perfil_inicio_rpm = valor
                            self.confirmacion_perfil = self.secuencia + 1
                    except ValueError:
                        pass
                if fila[1]=='REFERENCIA_TIPO':
                    self.curva=next((c for c,v in CURVAS.items() if str(v)==fila[2]),self.curva)
                if fila[1] in ('MARCAS_POR_VUELTA','MEDICION_INTERVALOS'):
                    try:
                        valor=int(fila[2])
                    except (ValueError, IndexError):
                        valor=0
                    if 1<=valor<=64:
                        if fila[1]=='MARCAS_POR_VUELTA': self.marcas_por_vuelta=valor
                        else: self.intervalos_medicion=valor
                self.evento(' · '.join(fila))
                self._evento_ensayo(fila[1], fila[2])
                for ronda in self._rondas():
                    ronda.evento(fila[1], fila[2], fila[0])
                return
            if tipo=='datos':
                self.angulo=int(fila[2])
                # El CSV antiguo no certifica validez y no se usa como RPM validada.
                self.rpm_csv=float(fila[1]); self.ultimo['rpm_csv']=self.rpm_csv; return
            d=dict(zip(ENCABEZADO_DIAGNOSTICO,fila))
            for k,v in list(d.items()):
                if k not in {'estado_medicion','modo','pid_estado'}:
                    d[k]=float(v) if v else math.nan
            self._acumular_error(d)
            self.diagnosticado=time.monotonic()
            d['rpm_csv']=self.rpm_csv
            d['angulo']=self.angulo
            d['t_pc_s']=time.monotonic()-self.inicio
            if d.get('modo') == 'PID':
                d['tramo_pid'] = self.tramo_pid
            d.update(velocidad_para_pantalla(d))
            self.ultimo=d
            self.historia.append(d.copy())
            for ronda in self._rondas():
                ronda.diagnostico(d)

    def recibir_sensor(self,linea,archivo):
        """Valida cambios GPIO independientes de las muestras de RPM a 10 Hz."""
        if not linea.startswith(('#SENSOR,','#SENSOR_MODE,','#SENSOR_LOST,')):
            return False
        campos=linea.split(',')
        try:
            valores=[int(v) for v in campos[1:]]
            if any(v<0 or v>4294967295 for v in valores): raise ValueError()
            tipo=campos[0]
            if tipo=='#SENSOR' and len(valores)==6 and valores[3] in (0,1):
                numero,tiempo,intervalo,nivel,aceptados,cortos=valores
                fila=['CAMBIO',numero,tiempo,intervalo,nivel,aceptados,cortos,'']
                with self.lock:
                    self.sensor['nivel']=nivel
                    self.sensor['cambios'].append(dict(numero=numero,tiempo_us=tiempo,
                        intervalo_us=intervalo,nivel=nivel,aceptados=aceptados,cortos=cortos))
            elif tipo=='#SENSOR_MODE' and len(valores)==3 and valores[0] in (0,1) and valores[2] in (0,1):
                activo,tiempo,nivel=valores
                fila=['INICIO' if activo else 'FIN','',tiempo,'',nivel,'','','']
                with self.lock:
                    if activo: self.sensor['cambios'].clear(); self.sensor['perdidos']=0
                    self.sensor['activo']=bool(activo); self.sensor['nivel']=nivel
                self.evento('Diagnóstico GPIO34 '+('ACTIVO' if activo else 'DESACTIVADO'))
            elif tipo=='#SENSOR_LOST' and len(valores)==1:
                fila=['PERDIDA','','','','','','',valores[0]]
                with self.lock: self.sensor['perdidos']=valores[0]
                self.evento('Diagnóstico GPIO34 perdió '+str(valores[0])+' cambios. Captura incompleta.')
            else: raise ValueError()
        except ValueError:
            self.evento('Registro GPIO34 inválido. Revisa serial.txt')
            return True
        csv.writer(archivo).writerow(fila); archivo.flush()
        if campos[0]=='#SENSOR':
            self.publicar_terminal(f"ISR {numero} | tiempo {tiempo} µs | intervalo {intervalo} µs | nivel {nivel} | aceptados {aceptados} | cortos {cortos}")
        return True

    def estado_actual(self):
        with self.lock:
            if self.ab_pendiente and time.monotonic() - self.ab_pendiente['inicio'] > 5:
                self.ab_pendiente = None
                self.antibloqueo = None
                self.ab_error = 'No llegó la confirmación del antibloqueo. Consulta la ESP32 y comprueba su versión de firmware.'
            edad=None if self.recibido is None else time.monotonic()-self.recibido
            return limpiar(dict(fuente=self.fuente,curva=self.curva,conexion=self.estado,error=self.error,
                marcas_por_vuelta=self.marcas_por_vuelta,intervalos_medicion=self.intervalos_medicion,
                ganancias_pid=self.ganancias_pid,confirmaciones_ganancias_pid=self.confirmaciones_ganancias_pid,
                regiones_pid=self.regiones_pid,
                confirmaciones_regiones_pid=self.confirmaciones_regiones_pid,
                perfil_inicio_rpm=self.perfil_inicio_rpm,confirmacion_perfil=self.confirmacion_perfil,
                periodo_pid_us=self.periodo_pid_us,confirmacion_periodo_pid=self.confirmacion_periodo_pid,
                antibloqueo=self.antibloqueo,confirmacion_antibloqueo=self.confirmacion_antibloqueo,
                ab_pendiente=self.ab_pendiente is not None,ab_error=self.ab_error,ab_resumen=self.ab_resumen,
                pert_armada=self.pert_armada, pert_momento=self.pert_momento,
                pert_rechazada=self.pert_rechazada,
                pert_espera=None if self.pert_pendiente is None else time.monotonic()-self.pert_pendiente,
                resumen_ensayo=self.resumen_ensayo,ronda_periodos=self.ronda.estado(),
                ronda_identificacion=self.identificacion.estado(),ronda_regiones=self.ronda_regiones.estado(),
                carpeta=self.carpeta,edad_s=edad,edad_diag_s=None if self.diagnosticado is None else time.monotonic()-self.diagnosticado,ultimo=self.ultimo,historia=self.historia,
                eventos=self.eventos,marcas_grafica=self.marcas_grafica,sensor=self.sensor,activo=self.hilo is not None and self.hilo.is_alive()))

    def iniciar(self,opciones):
        with self.operacion:
            if self.hilo and self.hilo.is_alive(): raise ValueError('Desconecta la fuente actual antes de cambiar')
            fuente=opciones.get('fuente')
            if fuente not in ('SIMULACION','ESP32'): raise ValueError('Fuente desconocida')
            curva=opciones.get('curva','lineal')
            if not isinstance(curva,str) or curva not in CURVAS:
                raise ValueError('Figura de referencia desconocida')
            if fuente=='ESP32' and curva not in ('lineal','exponencial'):
                raise ValueError('La ESP32 admite lineal y exponencial; coseno sigue solo en simulacion')
            simulador=None; puerto=None
            if fuente=='SIMULACION':
                valores={k:float(opciones.get(k,v)) for k,v in dict(rpm=1500,duracion=6,kp=.005,ki=0,kd=0).items()}
                simulador=Simulacion(FIRMWARE,curva=curva,**valores)
            else:
                import serial
                nombre=opciones.get('puerto','')
                if not isinstance(nombre,str) or not nombre or len(nombre)>200: raise ValueError('Indica un puerto serial')
                puerto=serial.Serial(nombre,115200,timeout=.1,write_timeout=.5,exclusive=True)
            try:
                fecha = ahora()
                nombre_carpeta = fecha.strftime('%Y%m%d_%H%M%S_%f')
                carpeta = self.salida / ('simuladas' if simulador else 'reales') / nombre_carpeta
                carpeta.mkdir(parents=True,exist_ok=False)
                meta=dict(fuente=fuente,interfaz=opciones.get('interfaz','panel'),curva_inicial=curva if simulador else None,codigos_referencia=CURVAS,fecha=fecha.isoformat(),
                    puerto=opciones.get('puerto') if puerto else None,
                    parametros=simulador.parametros if simulador else None,
                    modelo='dRPM/dt = -0.05*RPM - 300*u; retardo servo 0.12 s' if simulador else None,
                    medicion='ideal continua a 50 Hz, sin emulacion KY-033' if simulador else 'diagnostico del firmware')
                (carpeta/'metadatos.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
            except Exception:
                if puerto: puerto.close()
                if simulador: simulador.cerrar()
                raise
            with self.lock:
                self.fuente=fuente; self.curva=curva if simulador else None; self.estado='CONECTADO'; self.error=''; self.carpeta=str(carpeta)
                self.marcas_por_vuelta=None; self.intervalos_medicion=None
                self.ganancias_pid={}
                self.confirmaciones_ganancias_pid={}
                self.regiones_pid={}
                self.confirmaciones_regiones_pid={}
                self.perfil_inicio_rpm=None
                self.confirmacion_perfil=None
                self.antibloqueo = self.confirmacion_antibloqueo = None
                self._bloque_ab = Confirmacion()
                self.ab_pendiente = None
                self.ab_error = ''
                self.pert_armada = self.pert_pendiente = self.pert_momento = None
                self.pert_rechazada = False
                self.ab_resumen = dict(detecciones=0, liberaciones=0, fase='Sin ensayo')
                self.periodo_pid_us=None
                self.confirmacion_periodo_pid=None
                self.ensayo_error=None; self.resumen_ensayo=None
                self.historia.clear(); self.ultimo={}; self.angulo=None; self.recibido=None
                self.marcas_grafica.clear()
                self.tramo_pid = None
                self.sensor=dict(activo=False,nivel=None,perdidos=0,cambios=deque(maxlen=12))
                self.diagnosticado=None; self.rpm_csv=None
                self.inicio=time.monotonic(); self.simulador=simulador
                self.cancelacion_ronda_pendiente=False
                self.ronda=RondaPeriodos(self._enviar_ronda,self._guardar_ronda)
                self.identificacion=RondaIdentificacion(self._enviar_ronda,self._guardar_ronda)
                self.ronda_regiones = RondaRegiones(self._enviar_ronda, self._guardar_ronda)
                self.detener=threading.Event(); self.ordenes=queue.Queue(maxsize=64)
                self.hilo=threading.Thread(target=self.ejecutar,args=(carpeta,puerto,simulador),daemon=True)
                self.hilo.start()
            self.evento('Fuente conectada. Captura iniciada')

    def ejecutar(self,carpeta,puerto,simulador):
        try:
            with (carpeta/'datos_1.csv').open('x',newline='',encoding='utf-8') as datos, \
                 (carpeta/'eventos_1.csv').open('x',newline='',encoding='utf-8') as eventos, \
                 (carpeta/'diagnostico_1.csv').open('x',newline='',encoding='utf-8') as diagnostico, \
                 (carpeta/'serial.txt').open('x',encoding='utf-8') as crudo, \
                 (carpeta/'sensor_1.csv').open('x',newline='',encoding='utf-8') as sensor:
                csv.writer(sensor).writerow(['tipo','numero','tiempo_us','intervalo_us','nivel','aceptados','cortos','perdidos'])
                sensor.flush()
                registro=Registro(DestinoCSV(datos,'datos',self),DestinoCSV(eventos,'eventos',self),
                    DestinoCSV(diagnostico,'diagnostico',self),silencioso=True)
                pendiente=bytearray(); siguiente=time.monotonic(); numero=0
                while not self.detener.is_set():
                    while True:
                        try: orden=self.ordenes.get_nowait()
                        except queue.Empty: break
                        if orden=='pico_simulado': simulador.pico=True
                        elif simulador: simulador.comando(orden)
                        else: puerto.write((orden+'\n').encode('ascii')); puerto.flush()
                        if orden == 'cancelar': self.cancelacion_ronda_pendiente=False
                        self.evento('Orden enviada · '+orden)
                    if simulador:
                        espera=siguiente-time.monotonic()
                        if espera>0 and self.detener.wait(espera): break
                        lineas=simulador.paso(); numero+=1
                        # Se conserva diagnostico a 10 Hz y todo evento.
                        lineas=[x for x in lineas if x.startswith('#EVENT') or numero%5==0 or 'SOSPECHOSA' in x]
                        siguiente=max(siguiente+.02,time.monotonic())
                    else:
                        trozo=puerto.read(min(max(puerto.in_waiting,1),4096))
                        pendiente.extend(trozo)
                        if len(pendiente)>65536: raise ValueError('Linea serial demasiado larga o incompleta')
                        lineas=[]
                        while b'\n' in pendiente:
                            linea,_,resto=pendiente.partition(b'\n'); pendiente=bytearray(resto)
                            lineas.append(linea.decode('utf-8',errors='replace').strip())
                    for linea in lineas:
                        crudo.write(linea+'\n'); crudo.flush()
                        if self.recibir_sensor(linea,sensor): continue
                        if not simulador and linea.startswith('#READY'):
                            with self.lock:
                                self._abortar_rondas('La ESP32 se reinició durante la ronda.')
                            # Abrir USB puede reiniciar la placa: consultar otra vez tras su arranque.
                            with self.lock:
                                self._evento_antibloqueo(['-1', 'REINICIO', '1'])
                                self.pert_armada = self.pert_pendiente = self.pert_momento = None
                                self.pert_rechazada = False
                                self.tramo_pid = None
                                self.ganancias_pid = {}
                                self.confirmaciones_ganancias_pid = {}
                                self.regiones_pid = {}
                                self.confirmaciones_regiones_pid = {}
                                self.perfil_inicio_rpm = None
                                self.confirmacion_perfil = None
                                self.periodo_pid_us = None
                                self.confirmacion_periodo_pid = None
                            self.enviar('ganancias')
                            self.enviar('regiones')
                            self.enviar('perfil')
                            self.enviar('periodo_pid')
                            self.enviar('antibloqueo')
                        if linea.startswith(('#ESTADO,','#READY','#HELP')): self.evento(linea)
                        registro.procesar(linea)
                    with self.lock:
                        for ronda in self._rondas():
                            ronda.actualizar()
        except Exception as exc:
            with self.lock: self.error=str(exc)
            self.evento('Error de captura · '+str(exc))
        finally:
            with self.lock:
                self._abortar_rondas('La captura o la conexión se cerró durante la ronda.')
            if puerto:
                if self.cancelacion_ronda_pendiente:
                    try:
                        puerto.write(b'cancelar\n')
                        puerto.flush()
                        self.cancelacion_ronda_pendiente=False
                    except Exception:
                        self.evento('No se pudo confirmar el envío de cancelación de la ronda.')
                puerto.close()
            if simulador: simulador.cerrar()
            try:
                destino = carpeta.with_name(nombre_automatico(carpeta))
                if destino.exists():
                    raise FileExistsError(f'Ya existe {destino.name}')
                carpeta = carpeta.rename(destino)
            except (OSError, UnicodeError, ValueError) as exc:
                self.evento(f'Captura guardada con su nombre provisional · {exc}')
            with self.lock:
                self.carpeta = str(carpeta)
                self.estado='DESCONECTADO'; self.simulador=None
                self.antibloqueo = self.confirmacion_antibloqueo = None
                self._bloque_ab = Confirmacion()
                if self.ab_pendiente: self.ab_error = 'Se perdió la conexión antes de confirmar el antibloqueo.'
                self.ab_pendiente = None
            self.evento('Captura cerrada. No se envio cancelacion al dispositivo')

    def enviar(self,comando):
        with self.lock:
            if not self.hilo or not self.hilo.is_alive() or self.detener.is_set(): raise ValueError('No hay fuente conectada')
            if self._ronda_activa():
                if comando in ('cancelar', 'motor_off'):
                    self._abortar_rondas('Ronda cancelada por el operador.')
                    return
                consultas = ('estado', '?', 'v') if self.ronda_regiones.activa else (
                    'estado', 'ganancias', 'regiones', 'perfil', 'periodo_pid', 'antibloqueo', '?', 'v')
                if comando not in consultas:
                    raise ValueError('Hay una ronda en curso. Cancélala antes de modificar el ensayo.')
            es_pulso = isinstance(comando, str) and comando.startswith('pert')
            if es_pulso:
                if self.pert_pendiente is not None and time.monotonic() - self.pert_pendiente < 5:
                    raise ValueError('Hay una orden de perturbación esperando confirmación.')
                if self.fuente != 'ESP32' or self.ultimo.get('modo') in ('PREPARACION', 'DESCENSO_LIBRE', 'FIJO', 'PID'):
                    raise ValueError('Configura la perturbación en la ESP32 entre ensayos.')
            if comando in ('pid', 'auto_pid', 'preparar', 'auto_preparar'):
                if self.pert_pendiente is not None:
                    raise ValueError('Espera la confirmación de la perturbación o consulta la ESP32.')
                if self.pert_rechazada:
                    raise ValueError('Envía de nuevo la perturbación o desármala antes de iniciar.')
            if isinstance(comando, str) and (comando == 'antibloqueo' or comando.startswith('ab_')):
                if self.fuente != 'ESP32':
                    raise ValueError('El antibloqueo configurable requiere la ESP32. No se aplica a la simulación.')
                if comando.startswith('ab_') and (self.ab_pendiente or self.ultimo.get('modo') in ('PREPARACION', 'DESCENSO_LIBRE', 'FIJO', 'PID')):
                    raise ValueError('Espera la confirmación y configura el antibloqueo entre ensayos.')
            if comando in ('pid', 'auto_pid', 'auto_preparar', 'preparar') and (self.ab_pendiente or self.ab_error):
                raise ValueError('Confirma la configuración del antibloqueo antes de iniciar el ensayo.')
            if isinstance(comando,str) and comando.startswith('curva_'):
                validar_comando(comando)
                if self.fuente=='ESP32' and comando not in ('curva_lineal','curva_exponencial'):
                    raise ValueError('El coseno sigue disponible solo en simulacion')
            if isinstance(comando, str) and (comando == 'ganancias' or comando.startswith(('kp','ki','kd'))) and self.fuente != 'ESP32':
                raise ValueError('Las ganancias en tiempo de ejecución requieren la ESP32; configura la simulación antes de iniciarla')
            if isinstance(comando, str) and (comando == 'regiones' or comando.startswith(('region_', 'alta_', 'baja_'))) and self.fuente != 'ESP32':
                raise ValueError('El control por regiones requiere la ESP32.')
            if comando in ('periodo_pid', 'periodo20', 'periodo50') and self.fuente != 'ESP32':
                raise ValueError('El periodo configurable requiere la ESP32. La simulación conserva 20 ms.')
            if comando in ('perfil', 'perfil_1300', 'perfil_1100') and self.fuente != 'ESP32':
                raise ValueError('El perfil de velocidad requiere la ESP32')
            if comando in ('sensor_on','sensor_off') and self.fuente!='ESP32':
                raise ValueError('El diagnóstico GPIO34 requiere la ESP32 física')
            if comando=='pico_simulado':
                if self.fuente!='SIMULACION': raise ValueError('Disponible solo en simulacion')
            else: validar_comando(comando)
            try: self.ordenes.put_nowait(comando)
            except queue.Full: raise ValueError('Hay demasiadas ordenes pendientes')
            if es_pulso:
                self.pert_pendiente = time.monotonic()
                self.pert_rechazada = False

    def desconectar(self):
        with self.operacion:
            with self.lock:
                self._abortar_rondas('Se solicitó desconectar durante la ronda.')
            self.detener.set()
            if self.hilo:
                self.hilo.join(timeout=3)
                if self.hilo.is_alive(): raise ValueError('La captura todavia se esta cerrando')


def seleccionar_puertos_usb(puertos):
    """Sugiere USB y omite ttyS del sistema. El campo manual sigue disponible."""
    encontrados=list(puertos)
    candidatos=[p.device for p in encontrados if getattr(p,'vid',None) is not None
                or p.device.startswith(('/dev/ttyUSB','/dev/ttyACM'))]
    candidatos=sorted(set(candidatos))
    aviso=(str(len(candidatos))+' puertos USB detectados' if candidatos else
           'No se detecta un puerto USB. Revisa la conexion o escribe el puerto manualmente.')
    return dict(puertos=candidatos,omitidos=len(encontrados)-len(candidatos),aviso=aviso)


def crear_servidor(banco,puerto=8765):
    token=secrets.token_urlsafe(32)
    class Manejador(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def responder(self,estado,contenido,tipo='application/json'):
            datos=contenido.encode('utf-8') if isinstance(contenido,str) else json.dumps(limpiar(contenido),allow_nan=False,ensure_ascii=False).encode('utf-8')
            self.send_response(estado); self.send_header('Content-Type',tipo+'; charset=utf-8')
            self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Length',str(len(datos))); self.end_headers()
            self.wfile.write(datos)
        def do_GET(self):
            if self.path=='/':
                html=(RAIZ/'panel/index.html').read_text(encoding='utf-8').replace('__TOKEN__',token)
                self.responder(200,html,'text/html')
            elif self.path=='/api/estado': self.responder(200,banco.estado_actual())
            elif self.path=='/api/puertos':
                try:
                    from serial.tools.list_ports import comports
                    self.responder(200,seleccionar_puertos_usb(comports()))
                except ImportError: self.responder(200,dict(puertos=[],aviso='Instala pyserial para usar la ESP32'))
            else: self.responder(404,dict(error='Ruta desconocida'))
        def do_POST(self):
            if not secrets.compare_digest(self.headers.get('X-Panel-Token',''),token):
                self.responder(403,dict(error='Sesion no autorizada')); return
            try:
                largo=int(self.headers.get('Content-Length','0'))
                if not 0<largo<=4096: raise ValueError('Solicitud invalida')
                datos=json.loads(self.rfile.read(largo))
                if not isinstance(datos,dict): raise ValueError('Solicitud invalida')
                if self.path=='/api/iniciar': banco.iniciar(datos)
                elif self.path=='/api/comando': banco.enviar(datos.get('comando'))
                elif self.path=='/api/desconectar': banco.desconectar()
                else: self.responder(404,dict(error='Ruta desconocida')); return
                self.responder(200,dict(ok=True))
            except Exception as exc: self.responder(400,dict(error=str(exc)))
    return ThreadingHTTPServer(('127.0.0.1',puerto),Manejador)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--modo',choices=('panel','terminal'),default='panel')
    parser.add_argument('--puerto-web',type=int,default=8765)
    parser.add_argument('--salida',type=Path)
    parser.add_argument('--sin-abrir',action='store_true')
    fuente=parser.add_mutually_exclusive_group()
    fuente.add_argument('--simular',action='store_true',help='Simulacion en modo terminal')
    fuente.add_argument('--puerto-serial',help='Puerto ESP32 para el modo terminal')
    parser.add_argument('--curva',choices=tuple(CURVAS),default='lineal',help='Figura inicial de la simulacion en terminal')
    parser.add_argument('--rpm',type=float,default=1500)
    parser.add_argument('--duracion',type=float,default=6)
    parser.add_argument('--kp',type=float,default=.005)
    parser.add_argument('--ki',type=float,default=0)
    parser.add_argument('--kd',type=float,default=0)
    parser.add_argument('--vista-terminal',choices=('lineas','panel'),default='lineas',help='Terminal con historial de líneas o pantalla que se redibuja')
    parser.add_argument('--sin-color',action='store_true',help='Terminal sin colores, conserva actualizacion de pantalla')
    args=parser.parse_args()
    banco=Banco(args.salida or RAIZ.parent/'capturas'/args.modo)
    if args.modo=='terminal':
        if not args.simular and not args.puerto_serial:
            parser.error('En modo terminal elige --simular o --puerto-serial')
        from panel.terminal import ejecutar_terminal, ejecutar_terminal_lineas
        opciones=dict(fuente='SIMULACION' if args.simular else 'ESP32',puerto=args.puerto_serial,
            curva=args.curva,rpm=args.rpm,duracion=args.duracion,kp=args.kp,ki=args.ki,kd=args.kd)
        try:
            ejecutar=ejecutar_terminal if args.vista_terminal=='panel' else ejecutar_terminal_lineas
            return ejecutar(banco,opciones,args.sin_color)
        except (OSError,RuntimeError,ValueError,ImportError) as exc:
            print('No se pudo iniciar la terminal · '+str(exc),file=sys.stderr)
            return 1
    if args.simular or args.puerto_serial:
        parser.error('--simular y --puerto-serial se usan con --modo terminal')
    try:
        servidor=crear_servidor(banco,args.puerto_web)
    except OSError as exc:
        if exc.errno==98:
            print('El puerto '+str(args.puerto_web)+' esta ocupado. Cierra la otra instancia o usa --puerto-web con otro numero.',file=sys.stderr)
        else:
            print('No se pudo abrir el panel · '+str(exc),file=sys.stderr)
        return 1
    url=f'http://127.0.0.1:{servidor.server_port}'
    print('Panel del banco de frenado · '+url)
    print('Cerrar el navegador no cancela el ensayo. Usa Cancelar antes de desconectar.')
    if not args.sin_abrir: webbrowser.open(url)
    try: servidor.serve_forever()
    except KeyboardInterrupt: pass
    finally: banco.desconectar(); servidor.server_close()
    return 0


if __name__=='__main__': raise SystemExit(main())
