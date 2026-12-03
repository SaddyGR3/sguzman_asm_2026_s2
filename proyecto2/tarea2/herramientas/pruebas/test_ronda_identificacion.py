"""Adquisición automática de seis corridas con reloj y UART ficticios."""
from collections import deque
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ronda_identificacion import RondaIdentificacion
from panel_frenado import Banco
from registrar_ensayo import ENCABEZADO_DIAGNOSTICO
from test_ronda_periodos import Reloj

CONFIG = dict(duracion_libre_ms=1000, duracion_freno_ms=2000, perfil_rpm=1300, angulo_freno=35)


class SecuenciaIdentificacionTest(unittest.TestCase):
    def setUp(self):
        self.reloj, self.ordenes, self.estados = Reloj(), [], []
        self.r = RondaIdentificacion(self.ordenes.append, self.estados.append, reloj=self.reloj)
        self.r.iniciar('prueba', CONFIG)

    def evento(self, tipo, valor):
        self.r.evento(tipo, valor, round(self.reloj.t*1000))

    def diagnostico(self, rpm=50, modo='FINALIZADO', estado='RECIENTE', motor=0):
        self.r.diagnostico(dict(modo=modo, motor_encendido=motor, estado_medicion=estado,
            rpm_validada=rpm, antiguedad_us=1500000, perdidos_cola=0, pid_estado='INACTIVO'))

    def confirmar(self):
        for k, v in list(self.r.pendientes.items()):self.evento(k, v)

    def comenzar(self):
        self.confirmar()
        self.evento('AUTO_FIJO_ARMADO', self.r.angulo_objetivo)
        for k, v in [('MARCAS_POR_VUELTA', 6), ('MEDICION_INTERVALOS', 6), ('MEDICION_VUELTA_COMPLETA', 1)]:
            self.evento(k, v)
        self.evento('ENSAYO_FIJO_INICIO', self.r.indice + 1)
        self.evento('SERVO_CMD', self.r.angulo_objetivo)
        self.diagnostico(400, 'FIJO')

    def finalizar(self):
        self.reloj.avanzar(self.r.duracion_ms / 1000)
        self.evento('MOTOR_CMD', 0)
        self.evento('SERVO_CMD', 45)
        self.evento('ENSAYO_FIN_DURACION', self.r.indice + 1)
        self.diagnostico()

    def reposo(self):
        for _ in range(32):
            self.reloj.avanzar(.1)
            self.diagnostico()
            self.r.actualizar()

    def test_seis_corridas_confirmadas_duraciones_y_reservas(self):
        self.assertNotIn('auto_fijo45', self.ordenes)
        for i in range(6):
            self.comenzar()
            self.assertEqual(self.r.fase, 'ENSAYO')
            self.finalizar()
            if i < 5:
                self.assertEqual(self.r.fase, 'ESPERANDO REPOSO')
                self.reposo()
            else:
                self.assertTrue(self.r.activa)
                self.r.actualizar()
        self.assertEqual(self.r.fase, 'COMPLETADA')
        self.assertFalse(self.r.activa)
        self.assertEqual([c for c in self.ordenes if c.startswith('auto_')], ['auto_fijo45']*3+['auto_fijo35']*3)
        self.assertEqual([c['uso'] for c in self.r.corridas], ['ajuste', 'ajuste', 'reservada']*2)
        self.assertEqual([c['duracion_ms'] for c in self.r.corridas], [1000]*3+[2000]*3)
        self.assertEqual(self.estados[-1]['tipo'], 'identificacion')

    def test_sin_reposo_no_avanza_y_sin_diagnostico_aborta(self):
        self.comenzar();self.finalizar()
        for _ in range(40):
            self.reloj.avanzar(.1);self.diagnostico(600);self.r.actualizar()
        self.assertEqual(self.r.indice, 0)
        self.reloj.avanzar(2);self.r.actualizar()
        self.assertEqual(self.r.fase, 'INTERRUMPIDA')
        self.assertEqual(self.ordenes.count('auto_fijo45'), 1)

    def test_evento_del_sensor_tardio_no_interrumpe_la_ronda(self):
        self.comenzar()
        self.r.evento('MEDICION_PULSO_FUSIONADO', 30266, 9990)
        self.assertTrue(self.r.activa)
        self.assertEqual(self.r.epoca, 0)
        self.r.evento('REINICIO', 1, 0)
        self.assertEqual(self.r.fase, 'INTERRUMPIDA')

    def test_reposo_inferido_necesita_ultima_lectura_baja(self):
        self.comenzar();self.finalizar()
        self.r.ultima_rpm = 900
        self.diagnostico(math.nan, estado='SIN_SENAL')
        self.assertIsNone(self.r.reposo_desde)
        self.r.ultima_rpm = 200
        self.diagnostico(math.nan, estado='SIN_SENAL')
        self.assertIsNotNone(self.r.reposo_desde)
        self.assertEqual(self.r.corridas[-1]['criterio_reanudacion'], 'PARADA_INFERIDA')

    def test_fallo_reinicio_sensor_y_confirmacion_incorrecta(self):
        for tipo, valor in [('FALLO_MEDICION', 1), ('ENSAYO_CANCELADO', 1), ('REINICIO', 1),
                ('MARCAS_POR_VUELTA', 2), ('ENSAYO_DURACION_MS', 7000), ('ANGULO_ENSAYO_INVALIDO', 20)]:
            with self.subTest(tipo=tipo):
                self.setUp();self.evento(tipo, valor)
                self.assertEqual(self.r.fase, 'INTERRUMPIDA')
                self.assertEqual(self.ordenes[-1], 'cancelar')
                self.assertFalse(any(c.startswith('auto_') for c in self.ordenes))
        self.setUp();self.comenzar()
        self.r.evento('SERVO_CMD', 45, 0)
        self.assertEqual(self.r.fase, 'INTERRUMPIDA')

    def test_inicios_finales_y_diagnosticos_incompatibles(self):
        for tipo, valor in [('ENSAYO_PID_INICIO', 1), ('ENSAYO_FIJO_INICIO', 1)]:
            self.setUp();self.confirmar();self.evento(tipo, valor)
            self.assertFalse(self.r.activa)
        self.setUp();self.comenzar();self.evento('SERVO_CMD', 34)
        self.diagnostico(500, 'FIJO')
        self.assertFalse(self.r.activa)
        self.setUp();self.comenzar();self.evento('ENSAYO_FIN_DURACION', 9)
        self.assertFalse(self.r.activa)

    def test_persistencia_y_timeout_no_arrancan_motor(self):
        def fallo(_):raise OSError('sin espacio')
        ordenes = []
        r = RondaIdentificacion(ordenes.append, fallo, reloj=self.reloj)
        r.iniciar('x', CONFIG)
        self.assertEqual(ordenes, ['cancelar'])
        for _ in range(60):
            self.reloj.avanzar(.1);self.diagnostico(0, 'REPOSO');self.r.actualizar()
        self.assertFalse(self.r.activa)
        self.assertNotIn('auto_fijo45', self.ordenes)


class PuertoIdentificacion:
    in_waiting = 1
    def __init__(self, cortar=False):
        self.partes = deque([b'#READY: UART ficticia\n'])
        self.reloj = Reloj()
        self.ordenes = []
        self.numero = 0
        self.modo = 'REPOSO'
        self.duracion = 1000
        self.inicio = self.reloj.t
        self.angulo = 45
        self.perfil = 1300
        self.pulsos = 0
        self.cortar = cortar

    def evento(self, tipo, valor):
        self.partes.append(f'#EVENT,{round(self.reloj.t*1000)},{tipo},{valor}\n'.encode())

    def write(self, datos):
        c = datos.decode().strip();self.ordenes.append(c)
        if c.startswith('tiempo'):
            self.duracion=int(c[6:]);self.evento('ENSAYO_DURACION_MS',self.duracion)
        elif c in ('perfil_1300', 'perfil_1100', 'perfil'):
            if c != 'perfil':self.perfil=int(c[7:])
            self.evento('PERFIL_INICIO_RPM',self.perfil)
        elif c == 'ganancias':
            for k,v in [('KP',5000),('KI',4000),('KD',0)]:self.evento('PID_'+k+'_X1000000',v)
        elif c == 'periodo_pid':self.evento('PID_PERIODO_US',20000)
        elif c.startswith('auto_fijo'):
            self.numero+=1;self.angulo=int(c[9:]);self.inicio=self.reloj.t;self.modo='FIJO'
            self.evento('AUTO_FIJO_ARMADO',self.angulo)
            for k,v in [('MARCAS_POR_VUELTA',6),('MEDICION_INTERVALOS',6),('MEDICION_VUELTA_COMPLETA',1)]:self.evento(k,v)
            self.evento('ENSAYO_FIJO_INICIO',self.numero)
            self.evento('ENSAYO_DURACION_MS',self.duracion)
            self.evento('RPM_INICIAL_X100',self.perfil*100)
            self.evento('SERVO_CMD',self.angulo)
        elif c == 'cancelar':
            self.modo='CANCELADO';self.evento('ENSAYO_CANCELADO',self.numero)

    def read(self, cantidad):
        time.sleep(.001)
        if self.cortar and self.numero and self.reloj.t-self.inicio>.3:raise OSError('UART interrumpida')
        if self.partes:return self.partes.popleft()
        self.reloj.avanzar(.1)
        t=round((self.reloj.t-self.inicio)*1000)
        if self.modo=='FIJO' and t>=self.duracion:
            self.evento('MOTOR_CMD',0);self.evento('SERVO_CMD',45)
            self.evento('ENSAYO_FIN_DURACION',self.numero);self.modo='FINALIZADO'
        rpm = (self.perfil - (40 if self.angulo==45 else 130)*t/1000) if self.modo=='FIJO' else 50
        periodo=round(60000000/rpm);self.pulsos+=1
        d=dict.fromkeys(ENCABEZADO_DIAGNOSTICO,0)
        d.update(tiempo_ms=round(self.reloj.t*1000),tiempo_ensayo_ms=t,modo=self.modo,
            rpm_validada=round(60000000/periodo,2),periodo_us=periodo,antiguedad_us=10000,
            pulsos_aceptados=self.pulsos,estado_medicion='RECIENTE',pid_estado='INACTIVO')
        self.partes.append(('#DIAG,'+','.join(str(d[k]) for k in ENCABEZADO_DIAGNOSTICO)+'\n').encode())
        return self.partes.popleft()

    def flush(self):pass
    def close(self):pass


class IntegracionIdentificacionTest(unittest.TestCase):
    def esperar(self, condicion):
        limite=time.monotonic()+6
        while not condicion() and time.monotonic()<limite:time.sleep(.005)
        self.assertTrue(condicion())

    def test_exclusion_mutua_validacion_y_cancelacion_vacia_cola(self):
        with tempfile.TemporaryDirectory() as tmp:
            b=Banco(tmp);b.carpeta=tmp;b.fuente='ESP32';b.hilo=SimpleNamespace(is_alive=lambda:True)
            b.ultimo=dict(modo='REPOSO',motor_encendido=0);b.diagnosticado=time.monotonic()
            with self.assertRaisesRegex(ValueError,'ángulo'):b.iniciar_identificacion(dict(CONFIG,angulo_freno=25))
            b.iniciar_identificacion(CONFIG)
            self.assertEqual(b.ordenes.qsize(),2)
            with self.assertRaisesRegex(ValueError,'ronda'):b.iniciar_ronda({})
            with self.assertRaisesRegex(ValueError,'ronda'):b.enviar('auto_pid')
            b.enviar('cancelar')
            self.assertEqual(list(b.ordenes.queue),['cancelar'])
            self.assertEqual(b.identificacion.fase,'INTERRUMPIDA')
            self.assertEqual(json.loads(next(Path(tmp).glob('ronda_identificacion_*.json')).read_text())['fase'],'INTERRUMPIDA')

    def test_corte_uart_no_inicia_segunda_corrida(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=PuertoIdentificacion(cortar=True);b=Banco(tmp)
            try:
                with patch.dict(sys.modules,{'serial':SimpleNamespace(Serial=lambda *a,**k:p)}):
                    b.iniciar(dict(fuente='ESP32',puerto='ficticio'))
                self.esperar(lambda:b.diagnosticado is not None and b.ordenes.empty())
                b.identificacion.reloj=p.reloj;b.iniciar_identificacion(CONFIG)
                self.esperar(lambda:b.estado=='DESCONECTADO')
                self.assertEqual(b.identificacion.fase,'INTERRUMPIDA')
                self.assertEqual(p.ordenes.count('auto_fijo45'),1)
                self.assertEqual(p.ordenes[-1],'cancelar')
            finally:b.desconectar()

    def test_seis_csv_manifest_y_carga_con_roles_en_interfaz(self):
        from PySide6.QtWidgets import QApplication
        from escritorio.ventana import VentanaBanco
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            p=PuertoIdentificacion();b=Banco(tmp);v=None
            try:
                with patch.dict(sys.modules,{'serial':SimpleNamespace(Serial=lambda *a,**k:p)}):
                    b.iniciar(dict(fuente='ESP32',puerto='ficticio'))
                self.esperar(lambda:b.diagnosticado is not None and b.ordenes.empty())
                b.identificacion.reloj=p.reloj
                v=VentanaBanco(b,temporizadores=False);v.abrir_identificacion();d=v.identificacion
                d.duracion_libre.setValue(1);d.duracion_freno.setValue(2)
                d.iniciar_ronda_capturas()
                limite=time.monotonic()+8
                while (b.identificacion.fase!='COMPLETADA' or len(d.revisiones)!=6 or v._trabajos) and time.monotonic()<limite:
                    v.actualizar();app.processEvents();time.sleep(.005)
                self.assertEqual(b.identificacion.fase,'COMPLETADA',b.identificacion.motivo)
                self.assertEqual(len(d.revisiones),6,d.estado_capturas.text())
                self.assertTrue(all(e.utilizable for e in d.revisiones),[e.errores for e in d.revisiones])
                self.assertEqual([u.currentData() for u in d.usos],['libre_ajuste']*2+['libre_reservada']+['freno_ajuste']*2+['freno_reservada'])
                self.assertIsNone(d.resultado)
                self.assertEqual([c for c in p.ordenes if c.startswith('auto_')],['auto_fijo45']*3+['auto_fijo35']*3)
                manifest=json.loads(next(Path(b.carpeta).glob('ronda_identificacion_*.json')).read_text())
                self.assertEqual(manifest['fase'],'COMPLETADA')
                self.assertEqual(len(manifest['corridas']),6)
                d.grab().save('/tmp/identificacion-paso4/ronda.png')
            finally:
                b.desconectar()
                if v:v.close()


if __name__=='__main__':unittest.main()
