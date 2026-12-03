"""Gráficas nativas con Qt. Conservan los huecos de las mediciones inválidas."""
from bisect import bisect_left
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

VERDE = '#008478'
AZUL = '#3368e8'
NARANJA = '#d5692e'
MARCAS_VELOCIDAD = {
    'AB_OBS_CANDIDATO': ('#e98118', 'Candidato de antibloqueo'),
    'PERT_INICIO': ('#cf3048', 'Inicio de perturbación'),
}


def finito(valor):
    return isinstance(valor, (float, int)) and math.isfinite(valor)


def numero(valor, decimales=0):
    if not finito(valor):
        return '—'
    return f'{valor:,.{decimales}f}'.replace(',', ' ').replace('.', ',')


def ubicar_marcas(historia, marcas):
    """Usa el reloj de la ESP32 y el tramo PID para ubicar la marca sobre la curva."""
    tramos = {}
    for fila in historia:
        tramo = fila.get('tramo_pid')
        if tramo is not None and finito(fila.get('tiempo_ms')) and finito(fila.get('t_pc_s')):
            tramos.setdefault(tramo, []).append(fila)
    indices = {tramo: ([f['tiempo_ms'] for f in filas], filas) for tramo, filas in tramos.items()}
    puntos = []
    for marca in marcas:
        if marca['tipo'] not in MARCAS_VELOCIDAD or marca['tramo_pid'] not in indices:
            continue
        tiempos, filas = indices[marca['tramo_pid']]
        instante = marca['tiempo_ms']
        i = bisect_left(tiempos, instante)
        if i < len(filas) and tiempos[i] == instante:
            rpm = filas[i].get('rpm_validada')
            tiempo_pc = filas[i]['t_pc_s']
        elif 0 < i < len(filas) and 0 < tiempos[i] - tiempos[i-1] <= 250:
            a, b = filas[i-1], filas[i]
            anterior, siguiente = a.get('rpm_validada'), b.get('rpm_validada')
            if not finito(anterior) or not finito(siguiente):
                continue
            fraccion = (instante - tiempos[i-1]) / (tiempos[i] - tiempos[i-1])
            # La interpolación solo sitúa el punto. El evento no contiene una RPM.
            rpm = anterior + fraccion * (siguiente - anterior)
            tiempo_pc = a['t_pc_s'] + fraccion * (b['t_pc_s'] - a['t_pc_s'])
        else:
            continue
        if finito(rpm):
            puntos.append(dict(marca, rpm=rpm, t_pc_s=tiempo_pc))
    return puntos


class Grafica(QWidget):
    """Dibuja series sin rellenar huecos en las mediciones de RPM."""

    def __init__(self, titulo, series, parent=None, angular=False, grande=False, con_marcas=False):
        super().__init__(parent)
        self.titulo = titulo
        self.series = series
        self.angular = angular
        self.historia = []
        self.con_marcas = con_marcas
        self.mostrar_candidatos = True
        self.marcas = []
        self._marcas_dibujadas = []
        self.ventana = 30
        self.mostrar_cruda = False
        self._zona = QRectF()
        self._inicio = 0.0
        self._fin = 1.0
        self.setMouseTracking(True)
        self.setMinimumHeight(275 if grande else 205)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def establecer_datos(self, historia, ventana=30, mostrar_cruda=True, marcas=(), mostrar_candidatos=True):
        self.historia = historia
        self.ventana = ventana
        self.mostrar_cruda = mostrar_cruda
        self.mostrar_candidatos = mostrar_candidatos
        visibles = (marca for marca in marcas if mostrar_candidatos or marca['tipo'] != 'AB_OBS_CANDIDATO')
        self.marcas = ubicar_marcas(historia, visibles) if self.con_marcas else []
        self.update()

    def series_visibles(self):
        return [s for s in self.series if s[0] != 'rpm_cruda_grafica' or self.mostrar_cruda]

    def rango_tiempo(self):
        fin = self.historia[-1].get('t_pc_s', 0) if self.historia else 0
        inicio = max(0, fin - self.ventana)
        return inicio, max(fin, inicio + 1)

    def paintEvent(self, evento):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        exterior = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        painter.setPen(QPen(QColor('#dce3ed'), 1))
        painter.setBrush(QColor('#ffffff'))
        painter.drawRoundedRect(exterior, 10, 10)
        painter.setFont(QFont('sans-serif', 10, QFont.Weight.DemiBold))
        painter.setPen(QColor('#18243b'))
        painter.drawText(QRectF(16, 11, self.width() - 30, 22), self.titulo)
        painter.setFont(QFont('sans-serif', 8))
        x_leyenda = 17
        for clave, color, etiqueta in self.series_visibles():
            painter.setPen(QPen(QColor(color), 2))
            if clave.startswith('referencia'):
                painter.setPen(QPen(QColor(color), 2, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(x_leyenda, 44), QPointF(x_leyenda + 12, 44))
            painter.setPen(QColor('#65718a'))
            ancho = painter.fontMetrics().horizontalAdvance(etiqueta)
            painter.drawText(QPointF(x_leyenda + 17, 48), etiqueta)
            x_leyenda += ancho + 33
        if self.con_marcas:
            x_marca = x_leyenda
            for tipo, (color, etiqueta) in MARCAS_VELOCIDAD.items():
                if tipo == 'AB_OBS_CANDIDATO' and not self.mostrar_candidatos:
                    continue
                painter.setPen(QPen(QColor(color), 1.6))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(x_marca + 6, 44), 4, 4)
                painter.setPen(QColor('#65718a'))
                painter.drawText(QPointF(x_marca + 17, 48), etiqueta)
                x_marca += painter.fontMetrics().horizontalAdvance(etiqueta) + 33
        zona = QRectF(66, 65, max(1, self.width() - 85), max(1, self.height() - 101))
        self._zona = zona
        inicio, fin = self.rango_tiempo()
        self._inicio, self._fin = inicio, fin
        filas = [d for d in self.historia if finito(d.get('t_pc_s')) and d['t_pc_s'] >= inicio]
        series = self.series_visibles()
        valores = [d.get(clave) for d in filas for clave, _, _ in series if finito(d.get(clave))]
        minimo, maximo = min([0] + valores), max([1] + valores)
        if self.angular:
            minimo, maximo = 0, 95
        else:
            margen = (maximo - minimo) * .07
            maximo += margen
            if minimo < 0:
                minimo -= margen

        def x(t):
            return zona.left() + (t - inicio) / (fin - inicio) * zona.width()

        def y(v):
            return zona.bottom() - (v - minimo) / (maximo - minimo) * zona.height()

        painter.setFont(QFont('sans-serif', 8))
        for i in range(5):
            valor = minimo + (maximo - minimo) * i / 4
            altura = y(valor)
            painter.setPen(QColor('#e8edf4'))
            painter.drawLine(QPointF(zona.left(), altura), QPointF(zona.right(), altura))
            painter.setPen(QColor('#77849a'))
            painter.drawText(QRectF(1, altura - 8, 57, 17), Qt.AlignmentFlag.AlignRight,
                             numero(valor, 2 if maximo - minimo < 5 else 0))
        for i in range(6):
            t = inicio + (fin - inicio) * i / 5
            painter.setPen(QColor('#77849a'))
            painter.drawText(QRectF(x(t) - 27, zona.bottom() + 8, 54, 18),
                             Qt.AlignmentFlag.AlignCenter, numero(t, 1))
        if not valores:
            painter.setPen(QColor('#95a0b2'))
            painter.drawText(zona, Qt.AlignmentFlag.AlignCenter, 'Esperando datos de la fuente')
        painter.save()
        painter.setClipRect(zona.adjusted(-1, -1, 1, 1))
        for clave, color, _ in series:
            pen = QPen(QColor(color), 1.3 if clave == 'rpm_cruda_grafica' else 2)
            if clave.startswith('referencia'):
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            camino = QPainterPath()
            trazando = False
            for dato in filas:
                valor = dato.get(clave)
                if not finito(valor):
                    trazando = False
                    continue
                punto = QPointF(x(dato['t_pc_s']), y(valor))
                if trazando:
                    camino.lineTo(punto)
                else:
                    camino.moveTo(punto)
                    trazando = True
            painter.drawPath(camino)
        self._marcas_dibujadas = []
        visibles = [(marca, QPointF(x(marca['t_pc_s']), y(marca['rpm'])))
                    for marca in self.marcas if inicio <= marca['t_pc_s'] <= fin]
        candidatos = [punto for marca, punto in visibles if marca['tipo'] == 'AB_OBS_CANDIDATO']
        anillos = []
        for marca, centro in visibles:
            color, etiqueta = MARCAS_VELOCIDAD[marca['tipo']]
            perturbacion = marca['tipo'] == 'PERT_INICIO'
            cerca = perturbacion and any(math.hypot(centro.x() - p.x(), centro.y() - p.y()) <= 12
                                         for p in candidatos)
            if cerca:
                # El contorno conserva el centro y hace visible la perturbación junto al candidato.
                anillos.append((centro, color))
            else:
                radio = 6.5 if perturbacion else 3.5
                painter.setPen(QPen(QColor(color), 2 if perturbacion else 1.4))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(centro, radio, radio)
            detalle = (f"{marca['valor']}° al servo" if perturbacion else
                       numero(marca['valor'] / 100, 2) + ' RPM de exceso')
            self._marcas_dibujadas.append((centro, f"{etiqueta} · {detalle}", 12 if cerca else 9))
        for centro, color in anillos:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(color), 2))
            painter.drawEllipse(centro, 9, 9)
        painter.restore()

    def mouseMoveEvent(self, evento):
        if not self.historia or not self._zona.contains(evento.position()):
            QToolTip.hideText()
            return
        detalles = [texto for centro, texto, radio in self._marcas_dibujadas
                    if math.hypot(centro.x() - evento.position().x(),
                                  centro.y() - evento.position().y()) <= radio]
        if detalles:
            QToolTip.showText(evento.globalPosition().toPoint(), '\n'.join(detalles), self)
            return
        instante = self._inicio + (evento.position().x() - self._zona.left()) / self._zona.width() * (self._fin - self._inicio)
        dato = min(self.historia, key=lambda d: abs(d.get('t_pc_s', 0) - instante))
        lineas = [numero(dato.get('t_pc_s'), 2) + ' s']
        for clave, _, etiqueta in self.series_visibles():
            lineas.append(etiqueta + '  ' + numero(dato.get(clave), 2))
        if dato.get('cero_estimado') and any(s[0] == 'rpm_mostrada' for s in self.series):
            lineas.append('Cero estimado tras un segundo sin pulsos')
        QToolTip.showText(evento.globalPosition().toPoint(), '\n'.join(lineas), self)

    def leaveEvent(self, evento):
        QToolTip.hideText()
        super().leaveEvent(evento)
