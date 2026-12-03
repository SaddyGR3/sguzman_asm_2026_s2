"""Comparador de dos ensayos guardados. Funciona también sin conectar la ESP32."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from comparar_capturas import cargar_captura, comparar
from catalogo_capturas import resolver_carpeta_captura
from .graficas import AZUL, VERDE, Grafica, numero
from .selector_capturas import elegir_captura


class GraficaComparacion(Grafica):
    def rango_tiempo(self):
        if not self.historia:
            return 0, 1
        return self.historia[0]['t_pc_s'], max(self.historia[-1]['t_pc_s'], self.historia[0]['t_pc_s'] + .1)


class VentanaComparacion(QDialog):
    def __init__(self, padre, carpeta_inicial):
        super().__init__(padre)
        self.banco_ventana = padre
        self.carpeta_inicial = str(carpeta_inicial)
        self.ensayos = [[], []]
        self.resultado = None
        self.setWindowTitle('Comparar capturas PID')
        self.resize(1060, 850)
        self.setMinimumSize(800, 650)
        marco = QVBoxLayout(self)
        desplazamiento = QScrollArea()
        desplazamiento.setWidgetResizable(True)
        contenido = QWidget()
        raiz = QVBoxLayout(contenido)
        desplazamiento.setWidget(contenido)
        marco.addWidget(desplazamiento)
        ayuda = QLabel('Selecciona dos capturas terminadas y el ensayo de cada una. El tiempo se alinea al inicio del frenado.')
        ayuda.setWordWrap(True)
        raiz.addWidget(ayuda)
        fila = QHBoxLayout()
        self.carpetas, self.selectores, self.botones, self.detalles = [], [], [], []
        for i, nombre in enumerate(('A', 'B')):
            grupo = QGroupBox('Captura ' + nombre)
            caja = QVBoxLayout(grupo)
            boton = QPushButton('Abrir carpeta ' + nombre)
            boton.clicked.connect(lambda _, indice=i: self.seleccionar_carpeta(indice))
            etiqueta = QLabel('Sin seleccionar')
            etiqueta.setTextFormat(Qt.TextFormat.PlainText)
            etiqueta.setWordWrap(True)
            selector = QComboBox()
            selector.setMinimumContentsLength(15)
            selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            selector.currentIndexChanged.connect(self.actualizar_comparacion)
            detalle = QLabel('')
            detalle.setWordWrap(True)
            detalle.setMinimumHeight(detalle.fontMetrics().lineSpacing() * 3)
            self.carpetas.append(etiqueta)
            self.selectores.append(selector)
            self.botones.append(boton)
            self.detalles.append(detalle)
            for widget in (boton, etiqueta, selector, detalle):
                caja.addWidget(widget)
            fila.addWidget(grupo, 1)
        raiz.addLayout(fila)
        self.estado = QLabel('Abre una carpeta para cada ensayo.')
        self.estado.setWordWrap(True)
        self.estado.setTextFormat(Qt.TextFormat.PlainText)
        raiz.addWidget(self.estado)
        self.tabla = QTableWidget(2, 5)
        self.tabla.setHorizontalHeaderLabels(['Captura', 'Periodo nominal', 'MAE · RPM', 'RMSE · RPM', 'Cobertura válida'])
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tabla.verticalHeader().hide()
        self.tabla.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tabla.setMaximumHeight(105)
        raiz.addWidget(self.tabla)
        self.grafica = GraficaComparacion('Velocidad y referencia · RPM', [
            ('rpm_0', AZUL, 'Medida A'), ('referencia_0', AZUL, 'Referencia A'),
            ('rpm_1', VERDE, 'Medida B'), ('referencia_1', VERDE, 'Referencia B'),
        ], grande=True)
        raiz.addWidget(self.grafica, 1)
        self.avisos = QLabel('')
        self.avisos.setTextFormat(Qt.TextFormat.PlainText)
        self.avisos.setWordWrap(True)
        raiz.addWidget(self.avisos)
        self.temporizacion = QLabel('')
        self.temporizacion.setWordWrap(True)
        self.temporizacion.setMinimumHeight(self.temporizacion.fontMetrics().lineSpacing() * 2 + 4)
        raiz.addWidget(self.temporizacion)
        nota = QLabel('MAE es el error absoluto medio. RMSE da más peso a errores grandes. '
                      'Ambos usan solo instantes válidos para las dos capturas. Los huecos no se sustituyen por cero. '
                      'La gráfica aproxima la alineación a 100 ms, sin interpolar velocidades.')
        nota.setWordWrap(True)
        raiz.addWidget(nota)

    def seleccionar_carpeta(self, indice):
        carpeta = elegir_captura(self, 'Abrir captura PID', self.carpeta_inicial)
        if carpeta:
            self.cargar_carpeta(indice, carpeta)

    def cargar_carpeta(self, indice, carpeta):
        self.botones[indice].setEnabled(False)
        self.estado.setText('Leyendo captura…')

        def leer():
            try:
                return cargar_captura(carpeta), None
            except (ValueError, OSError, KeyError) as exc:
                return [], str(exc)

        def mostrar(resultado):
            ensayos, error = resultado
            self.botones[indice].setEnabled(True)
            if error:
                self.estado.setText(error)
                return
            self.establecer_captura(indice, carpeta, ensayos)

        self.banco_ventana._ejecutar('comparacion_' + str(indice), leer, mostrar)

    def establecer_captura(self, indice, carpeta, ensayos):
        carpeta = resolver_carpeta_captura(carpeta)
        self.ensayos[indice] = ensayos
        self.carpeta_inicial = str(Path(carpeta).parent)
        self.carpetas[indice].setText(Path(carpeta).name)
        self.carpetas[indice].setToolTip(str(carpeta))
        selector = self.selectores[indice]
        selector.blockSignals(True)
        selector.clear()
        for ensayo in ensayos:
            selector.addItem(ensayo.etiqueta)
        selector.blockSignals(False)
        self.actualizar_comparacion()

    def actualizar_comparacion(self):
        self.resultado = None
        self.tabla.clearContents()
        self.grafica.establecer_datos([], 30, False)
        self.avisos.setText('')
        self.temporizacion.setText('')
        elegidos = []
        for i in (0, 1):
            indice = self.selectores[i].currentIndex()
            if indice < 0 or not self.ensayos[i]:
                self.estado.setText('Abre una carpeta para cada ensayo.')
                return
            ensayo = self.ensayos[i][indice]
            cfg = ensayo.configuracion
            ganancias = ' · '.join(k + ' ' + numero(cfg.get('PID_' + k.upper() + '_X1000000', float('nan')) / 1e6, 6)
                                    for k in ('Kp', 'Ki', 'Kd'))
            curva = {0: 'Lineal', 1: 'Exponencial'}.get(cfg.get('REFERENCIA_TIPO'), 'Curva sin registrar')
            self.detalles[i].setText(ensayo.fuente + ' · ' + curva + ' · ' +
                numero(cfg.get('ENSAYO_DURACION_MS', float('nan')) / 1000, 1) + ' s · inicio ' +
                numero(cfg.get('RPM_INICIAL_X100', float('nan')) / 100) + ' RPM\n' + ganancias)
            elegidos.append(ensayo)
        try:
            r = comparar(*elegidos)
        except ValueError as exc:
            self.estado.setText(str(exc))
            return
        self.resultado = r
        self.estado.setText(f'Tramo común · {r["inicio_s"]:.1f} a {r["fin_s"]:.1f} s · '
            f'{r["muestras_comunes"]}/{r["posiciones"]} instantes válidos para ambas · '
            f'cobertura conjunta {r["cobertura_comun"]:.1f} %')
        for i, (ensayo, m) in enumerate(zip(elegidos, r['metricas'])):
            p = ensayo.configuracion.get('PID_PERIODO_US')
            textos = [('A' if i == 0 else 'B') + f' · ensayo {ensayo.numero}',
                      f'{p / 1000:g} ms' if p else 'Sin registrar', numero(m['mae'], 2),
                      numero(m['rmse'], 2), numero(m['cobertura'], 1) + ' %']
            for j, texto in enumerate(textos):
                self.tabla.setItem(i, j, QTableWidgetItem(texto))
        self.grafica.establecer_datos(r['grafica'], max(1, r['fin_s']), False)
        self.avisos.setText('\n'.join(r['avisos']) if r['avisos'] else
            'Las condiciones registradas coinciden salvo el periodo. Confirma también el mismo estado del montaje.')
        self.avisos.setStyleSheet('color: #955500;' if r['avisos'] else 'color: #008478;')
        textos = []
        for nombre, ensayo in zip(('A', 'B'), elegidos):
            t = ensayo.temporizacion
            if t:
                textos.append(nombre + ' · ' + str(t.get('PID_CALCULOS', '—')) + ' cálculos · intervalo ' +
                    numero(t.get('PID_DT_MIN_US', float('nan')) / 1000, 2) + ' a ' +
                    numero(t.get('PID_DT_MAX_US', float('nan')) / 1000, 2) + ' ms · omitidos ' +
                    str(t.get('PID_OMITIDOS', '—')) + ' · cálculo máximo ' +
                    str(t.get('PID_CALCULO_MAX_US', '—')) + ' µs')
            else:
                textos.append(nombre + ' · captura sin resumen completo de temporización.')
        self.temporizacion.setText('\n'.join(textos))
