"""Adquisición de tres corridas libres y tres con freno fijo por UART confirmada."""
import math

from ronda_periodos import RondaPeriodos


class RondaIdentificacion(RondaPeriodos):
    def __init__(self, enviar, guardar, **opciones):
        super().__init__(enviar, guardar, **opciones)
        self.epoca = 0
        self.tiempo_anterior = None
        self.armado = False
        self.sensor = {}
        self.angulo = None
        self.diagnostico_ensayo = False
        self.final_confirmado = False

    def estado(self):
        return dict(tipo='identificacion', id=self.identificador, activa=self.activa, fase=self.fase,
            corrida=self.indice + 1, configuracion=dict(self.configuracion),
            corridas=[dict(c) for c in self.corridas], motivo=self.motivo)

    def _configurar(self):
        c = self.configuracion
        self.grupo = 'libre' if self.indice < 3 else 'freno'
        self.angulo_objetivo = 45 if self.indice < 3 else c['angulo_freno']
        self.duracion_ms = c['duracion_libre_ms'] if self.indice < 3 else c['duracion_freno_ms']
        self.fase = 'CONFIGURANDO'
        self.limite = self.reloj() + 5
        self.pendientes = dict(ENSAYO_DURACION_MS=self.duracion_ms, PERFIL_INICIO_RPM=c['perfil_rpm'])
        self.sensor = {}
        self.armado = False
        self.angulo = None
        self.diagnostico_ensayo = False
        self.final_confirmado = False
        self._guardar()
        if self.activa:
            self.enviar('tiempo' + str(self.duracion_ms))
            self.enviar('perfil_' + str(c['perfil_rpm']))

    def evento(self, tipo, valor, tiempo_ms):
        t = float(tiempo_ms)
        if tipo != 'RPM_INICIO' and math.isfinite(t) and t >= 0:
            if self.tiempo_anterior is not None and t < self.tiempo_anterior - 250:
                self.epoca += 1
                self.tiempo_anterior = t
                self.abortar('El reloj de la ESP32 se reinició durante la ronda.')
            else:
                self.tiempo_anterior = max(self.tiempo_anterior, t) if self.tiempo_anterior is not None else t
        if not self.activa:
            return
        if (tipo.startswith(('FALLO_', 'PID_FALLO_', 'PID_ERROR_'))
                or tipo in ('ENSAYO_CANCELADO', 'PID_FIN_NO_CONFIRMADO', 'ENSAYO_OCUPADO',
                    'MOTOR_NO_HABILITADO', 'SENSOR_DIAGNOSTICO_ACTIVO', 'REINICIO')
                or 'RECHAZAD' in tipo or 'INVALID' in tipo or 'BLOQUEAD' in tipo):
            self.abortar('La ESP32 informó ' + tipo + '.')
            return
        v = float(valor)
        if self.fase == 'CONFIGURANDO' and tipo in self.pendientes:
            if v != self.pendientes[tipo]:
                self.abortar('La ESP32 confirmó una configuración diferente · ' + tipo + '.')
                return
            del self.pendientes[tipo]
            if not self.pendientes:
                self.fase = 'ESPERANDO INICIO'
                self.limite = self.reloj() + 85
                self._guardar()
                if self.activa:
                    self.enviar('auto_fijo' + str(self.angulo_objetivo))
        elif tipo in ('MARCAS_POR_VUELTA', 'MEDICION_INTERVALOS', 'MEDICION_VUELTA_COMPLETA'):
            esperado = 1 if tipo == 'MEDICION_VUELTA_COMPLETA' else 6
            if v != esperado:
                self.abortar('La ronda requiere seis ventanas y medición de vuelta completa.')
                return
            self.sensor[tipo] = int(v)
        elif tipo == 'AUTO_FIJO_ARMADO':
            if self.fase != 'ESPERANDO INICIO' or v != self.angulo_objetivo:
                self.abortar('El ángulo armado no corresponde a la corrida prevista.')
                return
            self.armado = True
        elif tipo in ('ENSAYO_FIJO_INICIO', 'ENSAYO_PID_INICIO'):
            if (tipo != 'ENSAYO_FIJO_INICIO' or self.fase != 'ESPERANDO INICIO'
                    or not self.armado or len(self.sensor) != 3 or not v.is_integer()):
                self.abortar('Se recibió un inicio sin las confirmaciones del ensayo fijo.')
                return
            self.corridas.append(dict(grupo=self.grupo, uso='reservada' if self.indice in (2, 5) else 'ajuste',
                angulo=self.angulo_objetivo, duracion_ms=self.duracion_ms,
                archivo='eventos_1.csv', epoca=self.epoca, numero=int(v), inicio_ms=t))
            self.ultima_rpm = None
            self.fase = 'ENSAYO'
            self.limite = self.reloj() + self.duracion_ms / 1000 + 7
            self._guardar()
        elif tipo == 'SERVO_CMD':
            self.angulo = v
        elif tipo == 'MOTOR_CMD' and self.fase == 'ENSAYO' and v != 0:
            self.abortar('Se ordenó encender el motor durante el tramo de identificación.')
        elif tipo == 'ENSAYO_DURACION_MS' and self.fase == 'ENSAYO' and v != self.duracion_ms:
            self.abortar('La duración registrada no corresponde a la corrida prevista.')
        elif tipo.startswith(('ENSAYO_FIN_', 'ENSAYO_PID_FIN_')):
            if (self.fase != 'ENSAYO' or not self.corridas or v != self.corridas[-1]['numero']
                    or tipo not in ('ENSAYO_FIN_DURACION', 'ENSAYO_FIN_DURACION_SIN_SENAL')
                    or not self.diagnostico_ensayo):
                self.abortar('El final no confirma una corrida fija completa con diagnóstico.')
                return
            if abs(t - self.corridas[-1]['inicio_ms'] - self.duracion_ms) > 250:
                self.abortar('La duración observada no corresponde a la corrida prevista.')
                return
            self.corridas[-1].update(final=tipo, fin_ms=t)
            self.fin_recibido = self.reloj()
            self.reposo_desde = None
            self.fase = 'ESPERANDO REPOSO' if self.indice < 5 else 'FINALIZANDO'
            self.limite = self.reloj() + 60
            self._guardar()

    def diagnostico(self, datos):
        if not self.activa:
            return
        if self.fase == 'ENSAYO':
            if (datos.get('modo') != 'FIJO' or datos.get('motor_encendido') != 0
                    or self.angulo != self.angulo_objetivo or datos.get('perdidos_cola') != 0):
                self.abortar('El diagnóstico no confirma el ángulo fijo, el motor apagado o la captura sin pérdidas.')
                return
            self.diagnostico_ensayo = True
        if self.fase == 'FINALIZANDO':
            self.ultima_diag = self.reloj()
            if datos.get('modo') in ('FALLO', 'CANCELADO'):
                self.abortar('El diagnóstico indica ' + datos['modo'] + '.')
            elif datos.get('modo') == 'FINALIZADO' and datos.get('motor_encendido') == 0:
                # Completar en actualizar, después del flush de la última fila CSV.
                self.final_confirmado = True
            return
        super().diagnostico(datos)

    def actualizar(self):
        if not self.activa:
            return
        ahora = self.reloj()
        if ahora - self.ultima_diag > 1.5:
            self.abortar('Se perdió el diagnóstico de la ESP32. La ronda no continúa.')
        elif ahora > self.limite:
            self.abortar('Se agotó la espera en ' + self.fase.lower() + '.')
        elif self.final_confirmado:
            self.fase, self.activa = 'COMPLETADA', False
            self._guardar()
        elif (self.fase == 'ESPERANDO REPOSO' and self.reposo_desde is not None
                and ahora - self.reposo_desde >= 3 and ahora - self.fin_recibido >= 3):
            self.indice += 1
            self._configurar()
