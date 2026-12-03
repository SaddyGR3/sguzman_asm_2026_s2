"""Visualización del modelo de referencia; comparación local sin enviar órdenes ni guardar ajustes."""
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel,
    QGroupBox, QMainWindow, QMessageBox, QPushButton, QScrollArea, QTabWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure

from analisis import modelo as m
from analisis import experimentos as exp
from comparar_capturas import leer_csv, numero
from catalogo_capturas import resolver_carpeta_captura
from identificar_capturas import revisar_captura, _epocas
from .selector_capturas import elegir_captura


def texto(caja, contenido):
    etiqueta = QLabel(contenido)
    etiqueta.setWordWrap(True)
    etiqueta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    caja.addWidget(etiqueta)
    return etiqueta


def tabla(caja, columnas, filas):
    vista = QTableWidget(0, len(columnas))
    vista.setHorizontalHeaderLabels(columnas)
    vista.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    vista.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    vista.horizontalHeader().setStretchLastSection(False)
    caja.addWidget(vista)
    llenar(vista, filas)
    return vista


def llenar(vista, filas):
    vista.setRowCount(len(filas))
    for i, fila in enumerate(filas):
        for j, valor in enumerate(fila):
            vista.setItem(i, j, QTableWidgetItem(str(valor)))
    vista.setFixedHeight(min(340, 50 + 31 * len(filas)))


def complejos(valores):
    return '; '.join(f'{z.real:.4f}{z.imag:+.4f}j' if abs(z.imag) > 1e-8
                     else f'{z.real:.4f}' for z in valores)


def leer_superposicion(carpeta):
    """Reutiliza la segmentación por ensayo y reinicio de la lectura existente.

    Grafica diagnóstico registrado, sin aplicar los filtros del ajuste. No exige
    que el ensayo sirva para identificación (p. ej., marcas antiguas ausentes).
    """
    carpeta = resolver_carpeta_captura(carpeta)
    corridas, omitidas = [], 0
    for e in revisar_captura(carpeta):
        if e.modo != 'FIJO':
            continue
        if e.angulo is None:
            omitidas += 1
            continue
        ruta = Path(carpeta) / e.archivo.replace('eventos_', 'diagnostico_')
        puntos = []
        for epoca, fila in _epocas(leer_csv(ruta)) if ruta.exists() else []:
            t = numero(fila.get('tiempo_ms'))
            rpm = numero(fila.get('rpm_validada'))
            if (epoca == e.epoca and e.inicio_ms <= t
                    and (e.fin_ms is None or t < e.fin_ms) and fila.get('modo') == 'FIJO'
                    and np.isfinite(rpm) and rpm >= 0):
                puntos.append(((t - e.inicio_ms) / 1000, rpm))
        if puntos:
            corridas.append((f'{e.angulo:g}° · {e.archivo} · ensayo {e.numero} · {e.fuente}',
                             np.asarray(puntos)))
        else:
            omitidas += 1
    return corridas, omitidas


class VentanaAnalisis(QMainWindow):
    def __init__(self, parent=None, carpeta=None):
        super().__init__(parent)
        self.setWindowTitle('Análisis · modelo, controlador y experimentos')
        self.resize(1200, 900)
        self.carpeta = str(carpeta or Path.cwd())
        self._firma = None
        self.kp, self.ki, self.origen = m.elegir_ganancias()
        self.capturas = []
        self.ajustes = []
        self.promedios = {}
        self.comparar_nuevos = False
        self.ts = m.TS
        self.pestanas = QTabWidget()
        self.pestanas.setObjectName('pestanasHerramienta')
        self.setCentralWidget(self.pestanas)
        self._modelo()
        self._controlador()
        self._experimentos()
        self.recalcular()

    def _pagina(self, nombre):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        contenido = QWidget()
        caja = QVBoxLayout(contenido)
        scroll.setWidget(contenido)
        self.pestanas.addTab(scroll, nombre)
        return caja

    def _figura(self, caja, alto):
        figura = Figure(figsize=(10, alto / 100), layout='constrained')
        canvas = FigureCanvasQTAgg(figura)
        canvas.setMinimumHeight(alto)
        caja.addWidget(NavigationToolbar2QT(canvas, self))
        caja.addWidget(canvas)
        return figura, canvas

    def _modelo(self):
        caja = self._pagina('Modelo')
        boton = QPushButton('Superponer captura')
        boton.clicked.connect(self.superponer)
        caja.addWidget(boton, alignment=Qt.AlignmentFlag.AlignLeft)
        self.estado_captura = texto(caja, 'Sin captura superpuesta. El ajuste comparativo no reemplaza el modelo guardado.')
        self.fig_modelo, self.canvas_modelo = self._figura(caja, 440)
        self.ax_modelo = self.fig_modelo.subplots()
        self.dibujar_modelo()

        texto(caja, '<b>Planta medida · motor apagado</b><br>'
              'Giro libre: dn/dt = −a − b·n; a = 41,34 RPM/s; b = 0,05481 s⁻¹.<br>'
              'Freno: dn/dt = −(a + c0(θ)) − (b + c1(θ))·n.<br>'
              'θ = 45 − 13·u; u ∈ [0, 1].<br>'
              'Solución: n(t) = (n₀ + (a+c0)/p)·exp(−pt) − (a+c0)/p.<br>'
              'Cálculo con a = 41,342 como validar.py y ajuste_freno.py; se trunca al detenerse.<br>'
              '<b>Linealización:</b> δṅ = −p·δn − K·δu; p = b + c1; K = ∂D/∂u.<br>'
              'G(s) = −K/(s+p); G(z) = −[K(1−α)/p]/(z−α); α = exp(−p·Ts).<br>'
              'K proviene de las pendientes de anticipación: 793, 1729 y 1001 RPM/s por unidad u.')
        tablas = QHBoxLayout()
        caja.addLayout(tablas)
        coeficientes = QVBoxLayout()
        anticipacion = QVBoxLayout()
        tablas.addLayout(coeficientes, 1)
        tablas.addLayout(anticipacion, 1)
        texto(coeficientes, '<b>Coeficientes del freno</b>')
        tabla(coeficientes, ['θ (°)', 'c0 (RPM/s)', 'c1 (s⁻¹)'],
              list(zip(m.ANGULOS, m.C0, m.C1)))
        texto(anticipacion, '<b>Anticipación vigente y tiempos medidos desde 1300 RPM</b> '
              '(los tiempos son experimentales, hasta la última lectura válida).')
        dec = dict(m.ANTICIPACION)
        tabla(anticipacion, ['θ (°)', 'Anticipación (RPM/s)', 'Tiempo promedio (s)'],
              [(a, dec.get(a, 0), t) for a, t in m.TIEMPOS])
        self.tabla_planta = tabla(caja, ['Punto', 'θ (°)', 'u', 'p (s⁻¹)', 'τ (s)', 'K', 'Polo s', 'Polo z'],
              [(p[0], p[1], p[2], f'{m.B+p[3]:.5f}', f'{1/(m.B+p[3]):.3f}', p[4],
                f'{-m.B-p[3]:.5f}', f'{np.exp(-(m.B+p[3])*m.TS):.5f}') for p in m.PUNTOS])
        self.fig_polos, self.canvas_polos = self._figura(caja, 320)
        self.axes_planta = self.fig_polos.subplots(1, 2)
        self.tabla_ajustes = tabla(caja,
            ['Corrida / promedio', 'θ (°)', 'c0 guardado / nuevo', 'c1 guardado / nuevo',
             'Polo s guardado / nuevo', 'Polo z guardado / nuevo', 'RMSE guardado', 'RMSE nuevo'], [])
        self.tabla_k = tabla(caja, ['Ángulos vecinos', 'K guardado', 'K nuevo (800 RPM)'], [])
        self.boton_nuevos = QPushButton('Ver polos con valores nuevos')
        self.boton_nuevos.setEnabled(False)
        self.boton_nuevos.clicked.connect(self.ver_nuevos)
        caja.addWidget(self.boton_nuevos)
        texto(caja, 'Comparación: a = 41,342 y b = 0,05481 fijos; muestras desde el inicio '
              'con RPM ≥ 100. Ajuste NumPy por búsqueda de p y mínimos cuadrados para c0 y n₀. '
              'Promedios aritméticos por ángulo; RMSE de promedios sobre todas sus muestras. '
              'El modelo guardado usa la RPM inicial medida. No se guardan parámetros nuevos.')
        texto(caja, '<b>Muestreo documentado: Ts = 20 ms; fs = 50 Hz</b><br>El servo recibe PWM a 50 Hz.<br>'
              'τ = 1/ω = 0,14–0,50 s → 7–25 muestras por constante de tiempo. '
              'fs = 50 Hz es ~45 veces el ancho de banda del lazo (7 rad/s ≈ 1,1 Hz), '
              'por encima de la regla habitual de 20 veces.<br>'
              'El sensor entrega un dato cada 7,7 ms a 1300 RPM y cada 33 ms a 300 RPM.<br>'
              '<b>Validez:</b> montaje y esponja reacomodados, zona de operación 33–36°, '
              'velocidad mayor a ~300 RPM. La ganancia cambia con el uso de la esponja. '
              '30° es parte del barrido medido; el control automático limita a 32°.')

    def dibujar_modelo(self):
        ax = self.ax_modelo
        ax.clear()
        t = np.linspace(0, 20, 1001)
        for angulo in (45, 38, 37, 36, 35, 34, 32, 30):
            ax.plot(t, m.velocidad(t, angulo), label=f'Modelo {angulo}°')
        for etiqueta, puntos in self.capturas:
            ax.plot(puntos[:, 0], puntos[:, 1], '--', alpha=.8, label=etiqueta)
        for etiqueta, angulo, ajuste in self.ajustes:
            datos = ajuste['datos']
            ax.plot(datos[:, 0], m.curva(datos[:, 0], ajuste['c0'], ajuste['c1'], ajuste['n0']),
                    ':', lw=2, label=f'Nuevo {etiqueta}')
        ax.set(xlabel='Tiempo desde inicio (s)', ylabel='Velocidad (RPM)',
               title='Frenado a ángulo fijo · modelo desde 1300 RPM', ylim=(0, None))
        ax.grid(alpha=.25)
        ax.legend(fontsize=8, ncol=2)
        self.canvas_modelo.draw_idle()

    def superponer(self):
        carpeta = elegir_captura(self, 'Superponer captura', self.carpeta)
        if not carpeta:
            return
        try:
            corridas, omitidas = leer_superposicion(carpeta)
        except (OSError, ValueError, KeyError) as exc:
            QMessageBox.warning(self, 'No se pudo leer la captura', str(exc))
            return
        self.carpeta = carpeta
        self.capturas = corridas
        self.estado_captura.setText(f'{carpeta}: {len(corridas)} corridas fijas; '
                                   f'{omitidas} omitidas por falta de ángulo único o datos. '
                                   'Se conservan su RPM inicial y tiempo de inicio registrados.')
        self.ajustar_capturas()
        self.dibujar_modelo()
        self.recalcular()

    def _controlador(self):
        caja = self._pagina('Controlador')
        texto(caja, '<b>PI digital documentado · Kd = 0</b><br>'
              'e[k] = n[k] − ref[k]; I[k] = I[k−1] + Ki·Ts·e[k].<br>'
              'Anti-windup por integración condicional: no integrar cuando u ≥ 1 y e > 0, '
              'o u ≤ 0 y e &lt; 0; I limitado a [−1, 1].<br>'
              'u = sat[0,1](u_ff + Kp·e + I); θ = round(45 − 13u).<br>'
              'u_ff: inversa interpolada de anticipación para extra = −dref/dt − (a + b·ref); '
              'si extra ≤ 0, u_ff = 0.<br>'
              'C(s) = Kp + Ki/s; C(z) = ((Kp + Ki·Ts)·z − Kp)/(z − 1).<br>'
              'e = n − ref y G &lt; 0 dan la característica '
              's² + (p + K·Kp)s + K·Ki = 0.<br>'
              'En z: (z−1)(z−α)zᵈ + K(1−α)/p·((Kp+Ki·Ts)z−Kp) = 0.')
        grupo = QGroupBox('Fundamentación del controlador')
        fundamento = QVBoxLayout(grupo)
        texto(fundamento, '<b>Por qué un PI:</b> la planta local es de primer orden, '
              'G(s) = −K/(s+p), así que un PI basta para ubicar los dos polos del lazo cerrado, '
              'y el integrador compensa la ganancia variable de la esponja.<br>'
              '<b>Por qué Kd = 0:</b> la medición es un promedio de una vuelta con ruido de ±20 RPM '
              'por los huecos desiguales; la derivada lo amplifica y solo movió más el servo '
              'sin bajar el error (corrida A5).<br>'
              'Corridas a 1300 RPM, referencia lineal de 6 s; RMSE en RPM con ref > 300.')
        tabla(fundamento, ['Corrida', 'Kp / Ki / Kd', 'RMSE', 'IAE', 'Servo movido', 'Saturado'], [
            ('30 nov 23:05–23:10', '0,010 / 0,004 / 0', '11,6–15,2', '58–65', '138–162°', '34–38 %'),
            ('A1', '0,005 / 0,004 / 0', '15,2', '70', '80°', '24 %'),
            ('A2', '0,003 / 0,004 / 0', '16,1', '64', '64°', '0 %'),
            ('A3', '0,005 / 0,008 / 0', '14,7', '64', '68°', '25 %'),
            ('A4', '0,005 / 0,002 / 0', '15,9', '67', '96°', '25 %'),
            ('A5', '0,005 / 0,004 / 0,0005', '17,3', '67', '138°', '29 %'),
            ('Conf. 1 y 2', '0,005 / 0,008 / 0', '17,4 y 14,5', '81 y 58', '—', '1 y 24 %')])
        texto(fundamento, 'Kp 0,010 hace saltar el servo entre 32° y 40° por el ruido; '
              'Kp 0,003 deja más error; Ki 0,002 y 0,004 dejan sesgo, que 0,008 corrige; '
              'Kd solo agrega movimiento. <b>Ganancias finales: Kp 0,005, Ki 0,008, Kd 0.</b>')
        caja.addWidget(grupo)
        self.ganancias = texto(caja, '')
        fila = QHBoxLayout()
        self.punto = QComboBox()
        self.punto.addItems([p[0] for p in m.PUNTOS])
        self.retardo = QComboBox()
        for ms in (0, 40, 120):
            self.retardo.addItem(f'{ms} ms', ms)
        self.selector_ts = QComboBox()
        for ms in (20, 50):
            self.selector_ts.addItem(f'{ms} ms', ms/1000)
        fila.addWidget(QLabel('Ts de análisis'))
        fila.addWidget(self.selector_ts)
        fila.addWidget(QLabel('Punto de operación'))
        fila.addWidget(self.punto)
        fila.addWidget(QLabel('Retardo'))
        fila.addWidget(self.retardo)
        caja.addLayout(fila)
        texto(caja, 'El selector Ts solo cambia el análisis; no cambia el periodo real de la placa. '
              'Retardo: d = round(retardo / Ts).')
        self.selector_ts.currentIndexChanged.connect(self.recalcular)
        self.punto.currentIndexChanged.connect(self.recalcular)
        self.retardo.currentIndexChanged.connect(self.recalcular)
        self.tabla_control = tabla(caja,
            ['Punto', 'Polos s (sin retardo)', 'ωn (rad/s)', 'ζ', 'Polos z dominantes', '|z| máx', 'Margen ×'], [])
        texto(caja, 'Margen: multiplicador de ganancia del lazo hasta |z| ≥ 1, '
              'barrido ×1,02 de polos.py; búsqueda hasta ×200 (≥200 indica límite). '
              'La tabla muestra hasta tres polos z por mayor módulo; pasa el cursor para verlos todos. '
              'Si ya es marginal o inestable, el barrido devuelve ×1. '
              'Con ganancias nulas pueden aparecer polos cancelados en la característica sin reducir.')
        texto(caja, 'Comparación nueva: un punto por ángulo (promedio si hay repeticiones). '
              'Con varios ángulos se usa el K del par vecino con centro más cercano; '
              'con uno solo se conserva el K del punto de diseño más cercano. '
              'Los polos nuevos se marcan con +; el diseño seleccionado, con ×.')
        self.tabla_nuevos = tabla(caja, ['Comparación', 'p', 'K', 'Polos s', 'Polos z'], [])
        self.fig_control, self.canvas_control = self._figura(caja, 850)
        self.axes = self.fig_control.subplots(2, 2).ravel()
        self.estado_control = texto(caja, '')
        texto(caja, 'Escalón unitario de desviación δref → δn, condiciones iniciales cero, '
              'T(z) = L(z)/(1+L(z)). Modelo lineal discreto con retardo, sin saturación, '
              'anticipación ni cuantización. Plano s: análisis continuo sin retardo. '
              'Planos z: análisis discreto con el retardo seleccionado. '
              'El PI se analiza con Kd = 0 aunque la app tenga otro Kd o periodo configurados; '
              'se usa el Ts elegido para todos los cálculos discretos.')

    def actualizar_ganancias(self, confirmadas=None, campos=None):
        firma = m.elegir_ganancias(confirmadas, campos)
        if firma != self._firma:
            self._firma = firma
            self.kp, self.ki, self.origen = firma
            self.recalcular()

    def recalcular(self, *_):
        if not hasattr(self, 'axes'):
            return
        kp, ki = self.kp, self.ki
        self.ts = ts = self.selector_ts.currentData()
        d = round(self.retardo.currentData()/1000/ts)
        for i in range(self.retardo.count()):
            ms = self.retardo.itemData(i)
            self.retardo.setItemText(i, f'{ms} ms · d = {round(ms/1000/ts)}')
        cs, cz = m.ceros_pi(kp, ki, ts)
        self.actualizar_modelo_discreto()
        self.ganancias.setText(f'Kp = {kp:g}; Ki = {ki:g}; {self.origen}. '
            f'Ts = {ts*1000:g} ms; C(z) = ({kp+ki*ts:g}z − {kp:g})/(z−1). '
            f'Polo C(s) = 0; cero = {format(cs, ".6g") if cs is not None else "sin cero finito"}. '
            f'Polo C(z) = 1; cero = {format(cz, ".6g") if cz is not None else "no definido (control nulo)"}.')
        resultados = [m.analizar(p, kp, ki, d, ts) for p in m.PUNTOS]
        llenar(self.tabla_control, [(p[0], complejos(r['s']), f'{r["wn"]:.3f}',
            f'{r["zeta"]:.3f}', complejos(r['z'][np.argsort(-abs(r['z']))][:3]), f'{r["radio"]:.5f}',
            f'{r["margen"]:.2f}' if r['margen'] < 200 else '≥200')
            for p, r in zip(m.PUNTOS, resultados)])
        for i, resultado in enumerate(resultados):
            beta = resultado['K']*(1-resultado['alpha'])/resultado['p']
            self.tabla_control.item(i, 4).setToolTip(complejos(resultado['z']) +
                f'\nα = {resultado["alpha"]:.7f}; G(z) = −{beta:.7g}/(z−{resultado["alpha"]:.7f})')
        r = resultados[self.punto.currentIndex()]
        for ax in self.axes:
            ax.clear()
            ax.axhline(0, color='gray', lw=.5)
            ax.axvline(0, color='gray', lw=.5)
            ax.grid(alpha=.25)
        ax = self.axes[0]
        ax.scatter([-r['p']], [0], marker='x', label='Polo planta')
        ax.scatter([0], [0], marker='x', label='Polo PI')
        if cs is not None:
            ax.scatter([cs], [0], marker='o', facecolors='none', edgecolors='C2', label='Cero PI')
        ax.scatter(r['s'].real, r['s'].imag, marker='x', label='Polos LC')
        ax.set(title='Plano s · sin retardo', xlabel='Re (s⁻¹)', ylabel='Im (s⁻¹)')
        ax.legend(fontsize=8)
        phi = np.linspace(0, 2*np.pi, 600)
        for ax in self.axes[1:3]:
            ax.plot(np.cos(phi), np.sin(phi), ':', color='gray', label='Círculo unitario')
            ax.scatter([r['alpha']], [0], marker='x', label='Polo planta')
            ax.scatter([1], [0], marker='x', label='Polo PI')
            if cz is not None:
                ax.scatter([cz], [0], marker='o', facecolors='none', edgecolors='C2', label='Cero PI')
            ax.scatter(r['z'].real, r['z'].imag, marker='x', label='Polos LC')
            ax.set(xlabel='Re', ylabel='Im')
        ax = self.axes[1]
        limite = max(1.15, r['radio'] * 1.1)
        ax.set(title=f'Plano z · retardo {self.retardo.currentData()} ms · d={d}', xlim=(-limite, limite), ylim=(-limite, limite))
        ax.set_aspect('equal', adjustable='box')
        ax.legend(fontsize=8)
        self.axes[2].set(title='Plano z · ampliación cerca de 1', xlim=(.65, 1.03), ylim=(-.25, .25))
        punto = m.PUNTOS[self.punto.currentIndex()]
        t, y = m.escalon(punto, kp, ki, d, ts=ts)
        self.axes[3].plot(t, y, label='δn / escalón δref')
        self.axes[3].axhline(1, color='gray', ls=':', label='Referencia')
        self.axes[3].set(title=f'Escalón lineal · {punto[0]}', xlabel='Tiempo (s)', ylabel='Desviación normalizada')
        self.axes[3].legend(fontsize=8)
        beta = r['K']*(1-r['alpha'])/r['p']
        self.estado_control.setText(f'{punto[0]}: α = {r["alpha"]:.7f}; '
                                   f'G(z) = −{beta:.7g}/(z−{r["alpha"]:.7f}); '
                                   f'|z| máximo = {r["radio"]:.5f}; '
                                   + ('estable.' if r['radio'] < 1 else 'marginal o inestable.'))
        self.dibujar_comparacion(kp, ki, d, ts)
        self.canvas_control.draw_idle()

    def ajustar_capturas(self):
        self.ajustes = []
        self.promedios = {}
        errores = []
        for etiqueta, puntos in self.capturas:
            angulo = float(etiqueta.split('°', 1)[0])
            try:
                ajuste = m.ajustar_corrida(puntos)
            except ValueError as exc:
                errores.append(f'{etiqueta}: {exc}')
                continue
            self.ajustes.append((etiqueta, angulo, ajuste))
        for angulo in sorted({a for _, a, _ in self.ajustes}):
            ajustes = [r for _, a, r in self.ajustes if a == angulo]
            self.promedios[angulo] = {clave: float(np.mean([r[clave] for r in ajustes]))
                                     for clave in ('c0', 'c1', 'p', 'n0')}
        self.comparar_nuevos = False
        self.boton_nuevos.setEnabled(bool(self.ajustes))
        avisos = errores + [f'{e}: p en límite de búsqueda; interpretar con cautela.'
                           for e, _, r in self.ajustes if r['limite']]
        self.estado_captura.setText(self.estado_captura.text() +
            f' Ajustadas: {len(self.ajustes)}. Modelo guardado conservado. ' + ' '.join(avisos))

    def actualizar_modelo_discreto(self):
        ts = self.ts
        llenar(self.tabla_planta,
               [(nombre, angulo, u, f'{m.B+c1:.5f}', f'{1/(m.B+c1):.3f}', K,
                 f'{-m.B-c1:.5f}', f'{np.exp(-(m.B+c1)*ts):.6f}')
                for nombre, angulo, u, c1, K in m.PUNTOS])
        for ax in self.axes_planta:
            ax.clear()
            ax.axhline(0, color='gray', lw=.5)
            ax.axvline(0, color='gray', lw=.5)
            ax.grid(alpha=.25)
        for nombre, p in [(p[0], m.B+p[3]) for p in m.PUNTOS] + [('giro libre', m.B)]:
            self.axes_planta[0].scatter([-p], [0], marker='x', label=nombre)
            self.axes_planta[1].scatter([np.exp(-p*ts)], [0], marker='x', label=nombre)
        self.axes_planta[0].set(title='Planta · plano s', xlabel='Re (s⁻¹)', ylabel='Im (s⁻¹)')
        phi = np.linspace(-.05, .05, 200)
        self.axes_planta[1].plot(np.cos(phi), np.sin(phi), ':', color='gray')
        self.axes_planta[1].set(title=f'Planta · plano z · Ts={ts*1000:g} ms',
                              xlabel='Re', ylabel='Im', xlim=(.985, 1.001), ylim=(-.01, .01))
        for ax in self.axes_planta:
            ax.legend(fontsize=8)
        self.canvas_polos.draw_idle()
        filas = []
        def fila(etiqueta, angulo, ajuste, corridas):
            c0 = np.interp(angulo, m.ANGULOS, m.C0)
            c1 = np.interp(angulo, m.ANGULOS, m.C1)
            errores_viejos, errores_nuevos = [], []
            for r in corridas:
                t, n = r['datos'].T
                errores_viejos.extend((m.curva(t, c0, c1, n[0])-n)**2)
                # El promedio de parámetros conserva el n0 ajustado de cada corrida.
                errores_nuevos.extend((m.curva(t, ajuste['c0'], ajuste['c1'], r['n0'])-n)**2)
            return (etiqueta, f'{angulo:g}', f'{c0:.4f} / {ajuste["c0"]:.4f}',
                    f'{c1:.6f} / {ajuste["c1"]:.6f}',
                    f'{-m.B-c1:.6f} / {-ajuste["p"]:.6f}',
                    f'{np.exp(-(m.B+c1)*ts):.6f} / {np.exp(-ajuste["p"]*ts):.6f}',
                    f'{np.sqrt(np.mean(errores_viejos)):.3f}', f'{np.sqrt(np.mean(errores_nuevos)):.3f}')
        for etiqueta, angulo, r in self.ajustes:
            filas.append(fila(etiqueta, angulo, r, [r]))
        for angulo, promedio in self.promedios.items():
            corridas = [r for _, a, r in self.ajustes if a == angulo]
            if len(corridas) > 1:
                filas.append(fila(f'Promedio ({len(corridas)} corridas)', angulo, promedio, corridas))
        llenar(self.tabla_ajustes, filas)
        filas_k = []
        for alto, bajo, K in m.ganancias_vecinas(self.promedios):
            guardado = ((np.interp(bajo, m.ANGULOS, m.C0)+800*np.interp(bajo, m.ANGULOS, m.C1)) -
                        (np.interp(alto, m.ANGULOS, m.C0)+800*np.interp(alto, m.ANGULOS, m.C1))) / ((alto-bajo)/13)
            filas_k.append((f'{alto:g}° → {bajo:g}°', f'{guardado:.3f}', f'{K:.3f}'))
        llenar(self.tabla_k, filas_k)

    def ver_nuevos(self):
        self.comparar_nuevos = True
        self.pestanas.setCurrentIndex(1)
        self.recalcular()

    def dibujar_comparacion(self, kp, ki, d, ts):
        if not self.comparar_nuevos:
            llenar(self.tabla_nuevos, [])
            return
        filas = []
        for punto in m.PUNTOS:
            r = m.analizar(punto, kp, ki, d, ts)
            filas.append((f'Diseño {punto[0]}', f'{r["p"]:.6f}', f'{r["K"]:.3f}',
                          complejos(r['s']), complejos(r['z'])))
        vecinos = m.ganancias_vecinas(self.promedios)
        limite_z = self.axes[1].get_xlim()[1]
        for angulo, ajuste in sorted(self.promedios.items()):
            diseno = min(m.PUNTOS, key=lambda p: abs(p[1]-angulo))
            K = diseno[4]
            fuente = f'K diseño {diseno[0]}'
            if vecinos:
                alto, bajo, K = min(vecinos, key=lambda v: abs((v[0]+v[1])/2-angulo))
                fuente = f'K nuevo {alto:g}°→{bajo:g}°'
            punto = (f'Nuevo {angulo:g}°', angulo, (45-angulo)/13, ajuste['c1'], K)
            r = m.analizar(punto, kp, ki, d, ts)
            limite_z = max(limite_z, r['radio']*1.1)
            etiqueta = f'Nuevo {angulo:g}° ({fuente})'
            filas.append((etiqueta, f'{r["p"]:.6f}', f'{K:.3f}', complejos(r['s']), complejos(r['z'])))
            self.axes[0].scatter(r['s'].real, r['s'].imag, marker='+', label=etiqueta)
            for ax in self.axes[1:3]:
                ax.scatter(r['z'].real, r['z'].imag, marker='+', label=etiqueta)
        llenar(self.tabla_nuevos, filas)
        self.axes[1].set(xlim=(-limite_z, limite_z), ylim=(-limite_z, limite_z))
        for ax in self.axes[:3]:
            ax.legend(fontsize=7)


    def _experimentos(self):
        caja = self._pagina('Experimentos')
        self.corridas_experimentos = []
        self.metricas_experimentos = []
        self.carpeta_experimentos = None
        self._fin_experimentos = None
        self._intentos_experimentos = 0
        grupo = QGroupBox('Criterio de funcionamiento · rapidez y precisión')
        criterio = QVBoxLayout(grupo)
        texto(criterio, 'Referencia común: <b>r(t) = max(0, n₀·(1 − t/T))</b>, '
              'con n₀ = RPM_INICIAL_X100 / 100 y t en segundos desde el inicio del ensayo. '
              'FIJO y PID se evalúan contra la misma recta y el mismo T, sin importar '
              'la duración configurada ni la referencia usada durante el ensayo.<br>'
              '<b>Tramo evaluado:</b> solo RPM válidas (rpm_validada finita y no negativa) '
              'con r(t) > 300 RPM. Debajo de 300 RPM la medición se retrasa '
              '(una vuelta dura 200 ms), el freno máximo ya no alcanza la recta '
              'y el modelo deja de valer.<br>'
              '<b>e = n − r</b>; RMSE = √(promedio de e²) [RPM]; '
              'IAE = Σ|eᵢ|·Δtᵢ [RPM·s]; error medio = promedio de 100·|e|/r [%]; '
              'sesgo = promedio de e [RPM].<br>'
              'IAE usa rectángulos por derecha entre muestras válidas del tramo, '
              'con los intervalos reales y primer Δt = 0; no extrapola antes ni después. '
              'Los huecos entre muestras válidas contribuyen con su duración real.<br>'
              'Solo PID: saturación = 100·N(u aplicada ≥ 0,999)/N evaluadas; '
              'servo movido = Σ|Δθ| de SERVO_CMD durante todo el ensayo. '
              'Si falta u en el tramo o no hay órdenes de servo, se muestra —.<br>'
              '<b>Cumple: error medio &lt; 3 %</b>. Sin muestras o sin n₀ registrado: no evaluable. '
              'La última lectura y el fin describen la rapidez observada; la marca se basa en el error medio.<br>'
              'Las ganancias salen de las corridas de ajuste, ver <b>Fundamentación</b> '
              'en la pestaña Controlador.')
        caja.addWidget(grupo)
        fila = QHBoxLayout()
        self.boton_cargar_experimentos = QPushButton('Cargar captura')
        self.boton_cargar_experimentos.clicked.connect(lambda: self.cargar_experimentos())
        fila.addWidget(self.boton_cargar_experimentos)
        fila.addWidget(QLabel('T común para todas las corridas'))
        self.t_experimentos = QComboBox()
        for T in (6, 12):
            self.t_experimentos.addItem(f'{T} s', T)
        self.t_experimentos.currentIndexChanged.connect(self.evaluar_experimentos)
        fila.addWidget(self.t_experimentos)
        self.ver_todas_experimentos = QComboBox()
        self.ver_todas_experimentos.addItems(['Corrida seleccionada', 'Ver todas'])
        self.ver_todas_experimentos.currentIndexChanged.connect(self.dibujar_experimentos)
        fila.addWidget(self.ver_todas_experimentos)
        caja.addLayout(fila)
        self.estado_experimentos = texto(caja, 'Sin captura cargada. Los cálculos son locales y no guardan cambios.')
        self.tabla_experimentos = tabla(caja,
            ['Nº', 'Tipo / configuración', 'n₀ (RPM)', 'RMSE (RPM)', 'IAE (RPM·s)',
             'Error medio (%)', 'Sesgo (RPM)', 'Saturación (%)', 'Servo movido (°)',
             'Última válida (s)', 'Evento de fin', 'Cumple', 'Pulsos rechazados', 'Pulsos fusionados'], [])
        self.tabla_experimentos.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla_experimentos.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabla_experimentos.itemSelectionChanged.connect(self.dibujar_experimentos)
        self.fig_experimentos, self.canvas_experimentos = self._figura(caja, 820)
        self.axes_experimentos = self.fig_experimentos.subplots(3, 1, sharex=True)
        texto(caja, '<b>Comparación por configuración y velocidad inicial</b>. '
              'Perfiles ~1100 y ~1300 RPM: n₀ a no más de 100 RPM del perfil; '
              'otras velocidades se muestran aparte. Media ± desviación estándar muestral '
              '(ddof = 1); con una sola corrida la desviación no está definida (—). '
              'Se informa el número evaluable para no ocultar corridas sin datos.')
        self.tabla_grupos_experimentos = tabla(caja,
            ['Perfil', 'Configuración', 'Corridas', 'Evaluables', 'RMSE (RPM)', 'IAE (RPM·s)',
             'Error medio (%)', 'Última válida (s)', 'Cumplen'], [])
        self.mejora_experimentos = texto(caja, 'Mejora RMSE medio FIJO / RMSE medio PID: sin datos.')
        self.fig_barras_experimentos, self.canvas_barras_experimentos = self._figura(caja, 340)
        self.ax_barras_experimentos = self.fig_barras_experimentos.subplots()
        self.dibujar_experimentos()

    def cargar_experimentos(self, carpeta=None, automatica=False):
        if carpeta is None:
            carpeta = elegir_captura(self, 'Cargar experimentos', self.carpeta_experimentos or self.carpeta)
        if not carpeta:
            return False
        try:
            corridas = exp.leer_experimentos(carpeta)
        except (OSError, ValueError, KeyError) as exc:
            if automatica:
                self.estado_experimentos.setText(f'No se pudo recargar {carpeta}: {exc}')
            else:
                QMessageBox.warning(self, 'No se pudo leer la captura', str(exc))
            return False
        self.carpeta_experimentos = str(carpeta)
        self.carpeta = str(carpeta)
        self.corridas_experimentos = corridas
        self.ver_todas_experimentos.blockSignals(True)
        self.ver_todas_experimentos.setCurrentIndex(0)
        self.ver_todas_experimentos.blockSignals(False)
        self.evaluar_experimentos()
        self.tabla_experimentos.selectRow(len(corridas)-1)
        self.tabla_experimentos.scrollToBottom()
        self.estado_experimentos.setText(f'{carpeta}: {len(corridas)} corridas · '
            f'fuente {corridas[-1].fuente}. ' + ('Recarga automática al finalizar ensayo. ' if automatica else '') +
            '— indica un dato ausente o no aplicable; los finales incompletos se conservan explícitos.')
        return True

    def evaluar_experimentos(self, *_):
        anterior = self.tabla_experimentos.currentRow()
        self.metricas_experimentos = [exp.evaluar(c, self.t_experimentos.currentData())
                                      for c in self.corridas_experimentos]
        def f(valor):
            return f'{valor:.2f}' if valor is not None and np.isfinite(valor) else '—'
        filas = []
        for c, r in zip(self.corridas_experimentos, self.metricas_experimentos):
            filas.append((c.numero, c.configuracion, f(c.n0), f(r['rmse']), f(r['iae']),
                          f(r['porcentaje']), f(r['sesgo']), f(r['saturacion']), f(r['servo']),
                          f(r['ultima']), c.fin,
                          '✓' if r['cumple'] is True else ('✗' if r['cumple'] is False else '—'),
                          r['rechazados'] if r['rechazados'] is not None else '—',
                          r['fusionados'] if r['fusionados'] is not None else '—'))
        self.tabla_experimentos.blockSignals(True)
        llenar(self.tabla_experimentos, filas)
        for i, c in enumerate(self.corridas_experimentos):
            self.tabla_experimentos.item(i, 0).setToolTip(
                f'{c.archivo} · época {c.epoca} · inicio {c.inicio_ms:g} ms')
        if filas:
            self.tabla_experimentos.selectRow(max(0, min(anterior, len(filas)-1)))
        self.tabla_experimentos.blockSignals(False)
        grupos, mejoras = exp.agrupar(self.corridas_experimentos, self.metricas_experimentos)
        def estadistica(par):
            media, desviacion = par
            return f'{f(media)} ± {f(desviacion)}'
        llenar(self.tabla_grupos_experimentos,
               [(g['perfil'], g['configuracion'], g['n'], g['evaluables'],
                 *[estadistica(g[k]) for k in ('rmse', 'iae', 'porcentaje', 'ultima')],
                 f'{g["cumplen"]}/{g["n"]}') for g in grupos])
        self.mejora_experimentos.setText('Mejora RMSE medio FIJO / RMSE medio PID '
            '(cada corrida tiene el mismo peso, reuniendo configuraciones de cada tipo): ' +
            ('; '.join(f'{p}: ' + (f'×{v:.2f}' if v is not None and np.isfinite(v) else
                                  ('∞ (PID con RMSE 0)' if v is not None else 'sin comparación'))
                       for p, v in mejoras) if mejoras else 'sin datos.'))
        ax = self.ax_barras_experimentos
        ax.clear()
        for i, (c, r) in enumerate(zip(self.corridas_experimentos, self.metricas_experimentos)):
            if r['rmse'] is not None:
                ax.bar(i, r['rmse'], color='C0' if c.tipo == 'FIJO' else 'C1')
            else:
                ax.text(i, 0, 'sin datos', rotation=90, va='bottom', fontsize=8)
        ax.set_xticks(range(len(self.corridas_experimentos)),
                      [f'{c.numero} · {c.tipo}' for c in self.corridas_experimentos], rotation=45, ha='right')
        ax.set(title='RMSE por corrida · FIJO azul · PID naranja', ylabel='RMSE (RPM)')
        ax.grid(axis='y', alpha=.25)
        self.canvas_barras_experimentos.draw_idle()
        self.dibujar_experimentos()

    def dibujar_experimentos(self, *_):
        for ax in self.axes_experimentos:
            ax.clear()
            ax.grid(alpha=.25)
        todas = self.ver_todas_experimentos.currentIndex() == 1
        indice = self.tabla_experimentos.currentRow()
        indices = range(len(self.corridas_experimentos)) if todas else ([indice] if indice >= 0 else [])
        referencias = set()
        for i in indices:
            c, r = self.corridas_experimentos[i], self.metricas_experimentos[i]
            color = 'C0' if c.tipo == 'FIJO' else 'C1'
            nombre = f'{i+1}: #{c.numero} {c.configuracion}'
            rpm = np.where(r['validas'], r['rpm'], np.nan)
            self.axes_experimentos[0].plot(r['t'], rpm, color=color, alpha=.8, label=nombre)
            if np.isfinite(c.n0) and c.n0 not in referencias:
                T = self.t_experimentos.currentData()
                t = np.linspace(0, max(T, r['t'][-1] if len(r['t']) else T), 201)
                self.axes_experimentos[0].plot(t, exp.referencia(t, c.n0, T), '--', color='gray',
                                              label=f'Ref. común n₀={c.n0:g}')
                referencias.add(c.n0)
            self.axes_experimentos[1].plot(r['t'], np.where(r['seleccion'], rpm-r['r'], np.nan),
                                          color=color, alpha=.8, label=nombre)
            servo = [(max(0, (t-c.inicio_ms)/1000), valor) for t, tipo, valor in c.eventos
                     if tipo == 'SERVO_CMD' and np.isfinite(valor)]
            if servo:
                t, angulo = np.asarray(servo).T
                fin = (c.fin_ms-c.inicio_ms)/1000 if c.fin_ms is not None else (
                    r['t'][-1] if len(r['t']) else t[-1])
                self.axes_experimentos[2].step(np.r_[t, max(fin, t[-1])], np.r_[angulo, angulo[-1]],
                                              where='post', color=color, alpha=.8, label=nombre)
            elif len(r['t']) and np.isfinite(r['u']).any():
                self.axes_experimentos[2].plot(r['t'], 45-13*r['u'], color=color, label=nombre+' (45−13u)')
        self.axes_experimentos[0].axhline(300, color='black', ls=':', label='300 RPM')
        self.axes_experimentos[0].set(title='Velocidad medida y referencia común', ylabel='RPM')
        self.axes_experimentos[1].axhline(0, color='gray', lw=.7)
        self.axes_experimentos[1].set(title='Error en el tramo evaluado · r > 300 RPM', ylabel='n − r (RPM)')
        self.axes_experimentos[2].set(title='Servo · eventos SERVO_CMD (o 45−13u si faltan)',
                                     ylabel='Ángulo (°)', xlabel='Tiempo de ensayo (s)')
        for ax in self.axes_experimentos:
            handles, _ = ax.get_legend_handles_labels()
            if handles:
                ax.legend(fontsize=7, ncol=2 if todas else 1)
        self.canvas_experimentos.draw_idle()

    def actualizar_sesion(self, estado):
        carpeta = estado.get('carpeta')
        finales = []
        for evento in estado.get('eventos', []):
            partes = evento.get('texto', '').split(' · ')
            if len(partes) >= 3 and exp.es_fin(partes[1]):
                finales.append((evento.get('id'), partes[1], partes[2]))
        if not carpeta:
            return
        resumen = estado.get('resumen_ensayo') or {}
        if finales:
            final = finales[-1]
        elif resumen:
            final = (f'resumen {resumen.get("modo")}', None, str(resumen.get('numero')))
        else:
            return
        firma = (str(carpeta), *final)
        if not self.isVisible():
            self._fin_experimentos = firma
            return
        if firma == self._fin_experimentos:
            return
        # La publicación del evento puede preceder al flush del CSV. Reintentar
        # en las siguientes actualizaciones existentes, sin crear temporizadores.
        if getattr(self, '_pendiente_experimentos', None) != firma:
            self._pendiente_experimentos = firma
            self._intentos_experimentos = 0
        self._intentos_experimentos += 1
        cargada = self.cargar_experimentos(carpeta, automatica=True)
        ultima = self.corridas_experimentos[-1] if cargada else None
        completa = (ultima is not None and str(ultima.numero) == firma[-1]
                    and ultima.fin != 'SIN FINAL REGISTRADO'
                    and (firma[-2] is None or ultima.fin == firma[-2]))
        if completa or self._intentos_experimentos >= 3:
            self._fin_experimentos = firma
