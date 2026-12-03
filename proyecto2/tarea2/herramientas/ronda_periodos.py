"""Secuencia de ensayos PID gobernada por confirmaciones de la ESP32."""
import math
import time

FINES = {'ENSAYO_PID_FIN_BAJA_RPM', 'ENSAYO_PID_FIN_PARADA'}


class RondaPeriodos:
    cantidad = 2

    def __init__(self, enviar, guardar, reloj=time.monotonic):
        self.enviar = enviar
        self.guardar = guardar
        self.reloj = reloj
        self.activa = False
        self.fase = 'SIN RONDA'
        self.identificador = None
        self.configuracion = {}
        self.corridas = []
        self.motivo = ''
        self.indice = 0
        self.ultima_diag = 0
        self.datos = {}
        self.ultima_rpm = None
        self.reposo_desde = None
        self.fin_recibido = 0
        self.limite = 0
        self.pendientes = {}

    def estado(self):
        return dict(id=self.identificador, activa=self.activa, fase=self.fase,
                    periodo_ms=self._periodo(), configuracion=dict(self.configuracion),
                    corridas=[dict(c) for c in self.corridas], motivo=self.motivo)

    def _guardar(self):
        try:
            self.guardar(self.estado())
        except OSError as exc:
            self.activa = False
            self.fase = 'INTERRUMPIDA'
            self.motivo = 'No se pudo guardar la ronda · ' + str(exc)
            self.enviar('cancelar')

    def iniciar(self, identificador, configuracion):
        if self.activa:
            raise ValueError('Ya hay una ronda en curso.')
        self.identificador = identificador
        self.configuracion = dict(configuracion)
        self.corridas = []
        self.motivo = ''
        self.indice = 0
        self.activa = True
        self.ultima_diag = self.reloj()
        self.ultima_rpm = None
        self._configurar()

    def _periodo(self):
        return (20, 50)[self.indice]

    def _configuracion_adicional(self):
        return {}, ()

    def _datos_corrida(self):
        return dict(periodo_ms=self._periodo())

    def _completar(self):
        self.fase = 'COMPLETADA'
        self.activa = False
        self._guardar()

    def _configurar(self):
        c = self.configuracion
        periodo = self._periodo()
        esperados, ordenes = self._configuracion_adicional()
        self.fase = 'CONFIGURANDO'
        self.limite = self.reloj() + 5
        self.pendientes = dict(PID_PERIODO_US=periodo * 1000,
            REFERENCIA_TIPO=0 if c['curva'] == 'lineal' else 1,
            ENSAYO_DURACION_MS=c['duracion_ms'], PERFIL_INICIO_RPM=c['perfil_rpm'],
            **{'PID_' + k.upper() + '_X1000000': round(c[k] * 1000000) for k in ('kp', 'ki', 'kd')}, **esperados)
        self._guardar()
        if not self.activa:
            return
        for orden in ('periodo' + str(periodo), 'curva_' + c['curva'],
                      'tiempo' + str(c['duracion_ms']), 'perfil_' + str(c['perfil_rpm']),
                      *[k + format(c[k], '.6f') for k in ('kp', 'ki', 'kd')], *ordenes):
            self.enviar(orden)

    def abortar(self, motivo):
        if not self.activa:
            return
        self.activa = False
        self.fase = 'INTERRUMPIDA'
        self.motivo = motivo
        self.enviar('cancelar')
        self._guardar()

    def evento(self, tipo, valor, tiempo_ms):
        if not self.activa:
            return
        if (tipo.startswith(('FALLO_', 'PID_FALLO_', 'PID_ERROR_')) or tipo in ('ENSAYO_CANCELADO', 'PID_FIN_NO_CONFIRMADO',
                'ENSAYO_OCUPADO', 'MOTOR_NO_HABILITADO', 'SENSOR_DIAGNOSTICO_ACTIVO',
                'PID_GANANCIAS_NO_CONFIGURADAS', 'PID_ACTUACION_DESHABILITADA', 'REINICIO')
                or ('RECHAZAD' in tipo and tipo != 'PID_LECTURA_RECHAZADA_RPM')
                or 'INVALID' in tipo or 'BLOQUEAD' in tipo):
            self.abortar('La ESP32 informó ' + tipo + '.')
            return
        if self.fase == 'CONFIGURANDO' and tipo in self.pendientes:
            if int(valor) != self.pendientes[tipo]:
                self.abortar('La ESP32 confirmó una configuración diferente · ' + tipo + '.')
                return
            del self.pendientes[tipo]
            if not self.pendientes:
                self.fase = 'ESPERANDO INICIO'
                self.limite = self.reloj() + 85
                self._guardar()
                if self.activa:
                    self.enviar('auto_pid')
        elif self.fase == 'ESPERANDO INICIO' and tipo == 'ENSAYO_PID_INICIO':
            self.corridas.append(dict(self._datos_corrida(), numero=int(valor), inicio_ms=float(tiempo_ms)))
            self.ultima_rpm = None
            self.fase = 'ENSAYO'
            self.limite = self.reloj() + self.configuracion['duracion_ms'] / 1000 + 7
            self._guardar()
        elif self.fase == 'ENSAYO' and tipo in FINES:
            if int(valor) != self.corridas[-1]['numero']:
                self.abortar('El final recibido no pertenece al ensayo de la ronda.')
                return
            self.corridas[-1].update(final=tipo, fin_ms=float(tiempo_ms))
            self.fin_recibido = self.reloj()
            self.reposo_desde = None
            self.fase = 'ESPERANDO REPOSO' if self.indice + 1 < self.cantidad else 'FINALIZANDO'
            self.limite = self.reloj() + 15
            self._guardar()

    def diagnostico(self, datos):
        if not self.activa:
            return
        self.ultima_diag = self.reloj()
        self.datos = datos
        rpm = datos.get('rpm_validada')
        if (datos.get('estado_medicion') == 'RECIENTE' and isinstance(rpm, (float, int))
                and math.isfinite(rpm) and datos.get('pid_estado') != 'MEDICION_INVALIDA'):
            self.ultima_rpm = rpm
        if datos.get('modo') in ('FALLO', 'CANCELADO'):
            self.abortar('El diagnóstico indica ' + datos['modo'] + '.')
            return
        if self.fase not in ('ESPERANDO REPOSO', 'FINALIZANDO'):
            return
        if datos.get('modo') != 'FINALIZADO' or datos.get('motor_encendido') != 0:
            self.reposo_desde = None
            return
        if self.fase == 'FINALIZANDO':
            self._completar()
            return
        baja = (datos.get('estado_medicion') == 'RECIENTE' and
                isinstance(rpm, (float, int)) and math.isfinite(rpm) and 0 <= rpm <= 100)
        inferida = (datos.get('estado_medicion') == 'SIN_SENAL' and
                    datos.get('antiguedad_us', 0) >= 1000000 and
                    self.ultima_rpm is not None and 0 <= self.ultima_rpm <= 350)
        if baja or inferida:
            if self.reposo_desde is None:
                self.reposo_desde = self.reloj()
            self.corridas[-1]['criterio_reanudacion'] = 'BAJA_RPM' if baja else 'PARADA_INFERIDA'
        else:
            self.reposo_desde = None

    def actualizar(self):
        if not self.activa:
            return
        ahora = self.reloj()
        if ahora - self.ultima_diag > 1.5:
            self.abortar('Se perdió el diagnóstico de la ESP32. La ronda no continúa.')
        elif ahora > self.limite:
            self.abortar('Se agotó la espera en ' + self.fase.lower() + '.')
        elif (self.fase == 'ESPERANDO REPOSO' and self.reposo_desde is not None
                and ahora - self.reposo_desde >= 3 and ahora - self.fin_recibido >= 3):
            self.indice += 1
            self._configurar()
