"""Ronda de tres pares con ganancias fijas y por regiones."""
from ronda_periodos import RondaPeriodos


CAMPOS_REGIONES = {
    'umbral_rpm': 'PID_REGION_UMBRAL_RPM',
    'banda_rpm': 'PID_REGION_BANDA_RPM',
    **{f'{zona}_{ganancia}': f'PID_{zona.upper()}_{ganancia.upper()}_X1000000'
       for zona in ('alta', 'baja') for ganancia in ('kp', 'ki', 'kd')},
}


class RondaRegiones(RondaPeriodos):
    cantidad = 6

    def _periodo(self):
        return self.configuracion.get('periodo_ms')

    def _datos_corrida(self):
        return dict(super()._datos_corrida(), regional=bool(self.indice % 2))

    def estado(self):
        return dict(super().estado(), tipo='regiones', paso=self.indice + 1,
                    cantidad=self.cantidad, regional=bool(self.indice % 2))

    def _configuracion_adicional(self):
        regiones = self.configuracion['regiones']
        regional = self.indice % 2
        esperados = {evento: round(regiones[clave] * (1 if clave.endswith('_rpm') else 1000000))
                     for clave, evento in CAMPOS_REGIONES.items()}
        esperados['PID_REGION_MODO'] = regional
        return esperados, ('region_on' if regional else 'region_off',)

    def _completar(self):
        modo_anterior = self.configuracion['regiones']['modo']
        if modo_anterior == self.indice % 2:
            super()._completar()
            return
        self.fase = 'RESTAURANDO'
        self.limite = self.reloj() + 5
        self._guardar()
        if self.activa:
            self.enviar('region_on' if modo_anterior else 'region_off')

    def evento(self, tipo, valor, tiempo_ms):
        if self.activa and self.fase == 'RESTAURANDO' and tipo == 'PID_REGION_MODO':
            if int(valor) == self.configuracion['regiones']['modo']:
                super()._completar()
            else:
                self.abortar('La ESP32 no confirmó el modo de ganancias que estaba activo al comenzar.')
            return
        super().evento(tipo, valor, tiempo_ms)
