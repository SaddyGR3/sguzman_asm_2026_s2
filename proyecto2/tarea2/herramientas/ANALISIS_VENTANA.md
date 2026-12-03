# Ventana Análisis — guía de reimplementación

Trabajo para `exp/ventana-analisis`, actualizado el 2 de diciembre de 2026.
No se usó git para consultar ni cambiar ramas. Para incorporar este trabajo en
development, reimplementar los cambios descritos aquí.

## Alcance y archivos

Solo cambia la app. No se modificaron firmware, `referencia_analisis/`,
`escritorio/identificacion.py`, `modelo_identificacion.py` ni
`identificar_capturas.py`. No se abrió hardware ni un puerto serial real.
El documento de contexto corregido se consume tal como lo entregó el usuario.

| Archivo relativo a herramientas/ | Responsabilidad |
| --- | --- |
| `analisis/__init__.py` | Paquete de cálculo independiente de Qt. |
| `analisis/modelo.py` | Constantes, curvas, PI, polos, margen, escalón, selección de ganancias, ajuste NumPy y K entre ángulos vecinos. |
| `escritorio/ventana_analisis.py` | Modelo y Controlador, tablas, figuras Matplotlib con navegación, carga de captura y comparación temporal en memoria. |
| `escritorio/ventana.py` | Botón Análisis, instancia hija reutilizable, sincronización de ganancias y comprobación de origen confirmado. |
| `pruebas/test_analisis_modelo.py` | Regresión contra referencias, ajuste sintético, retardos/Ts, escalón independiente, origen y flujos Qt sin hardware. |
| `requirements-escritorio.txt` | Incluye `numpy>=1.26,<3`, además de PySide6, pyserial y matplotlib. |

Todas las tablas de Análisis usan `ResizeToContents` y
`setStretchLastSection(False)`: ninguna columna se estira para llenar el espacio.
Las tablas largas conservan desplazamiento horizontal y vertical.

## Integración en la ventana principal

- `boton_analisis` se agrega junto a Identificación y abre `abrir_analisis`.
  La instancia se crea bajo demanda y se reutiliza al cerrar y volver a abrir.
- `valueChanged` de los campos de ganancias llama a `_actualizar_analisis`.
  El flujo periódico existente también lo llama después de actualizar ganancias.
  No se agregan temporizadores, consultas a la placa ni comandos.
- `_actualizar_analisis` pasa como confirmadas únicamente las ganancias con una
  entrada en `confirmaciones_ganancias_pid`, fuente ESP32 y estado `activo`.
  El banco existente vacía valores y revisiones al conectar y al reiniciarse;
  así la revisión corresponde a la conexión actual. Un estado desconectado con
  ganancias antiguas nunca se presenta como ESP32.
- Prioridad individual por ganancia: **ESP32** confirmada, **campo**, **documentado**.
  Los valores documentados son Kp = 0.005, Ki = 0.008. Sin confirmación se conserva
  el valor real del campo; por ejemplo, Ki = 0.004 no se sustituye por 0.008.
  `_firma` evita repetir cálculos cuando ganancias y origen no han cambiado.

## Modelo y muestreo

Se conservan las constantes de `validar.py`: a = **41.342**, b = **0.05481**,
la tabla completa ANG/C0/C1 (incluido 30°), anticipación y tiempos experimentales.
Los puntos suave, medio y fuerte conservan los c1/K explícitos de `polos.py`:
K = 793, 1729 y 1001. No se sustituyen por pendientes de la tabla c0/c1.
Las curvas de referencia parten de 1300 RPM y se detienen en cero.

Se eliminó la antigua nota de discrepancia. El texto de muestreo es:

> τ = 1/ω = 0,14–0,50 s → 7–25 muestras por constante de tiempo.
> fs = 50 Hz es ~45 veces el ancho de banda del lazo (7 rad/s ≈ 1,1 Hz),
> por encima de la regla habitual de 20 veces.

Se mantienen las tasas del sensor (7,7 ms a 1300 RPM y 33 ms a 300 RPM), las
advertencias de validez de la esponja y la zona de operación 33–36° sobre
aproximadamente 300 RPM. El barrido incluye 30° y el control limita a 32°.

Modelo muestra un plano s y un plano z ampliado cerca de 1, con los polos
s = −(b+c1), z = exp(−(b+c1)Ts) de los tres puntos y del giro libre (s = −b).
La tabla y el plano z siguen el Ts elegido en Controlador.

## Controlador y fundamentación

El recuadro **Fundamentación del controlador** explica:

- La planta local G(s) = −K/(s+p) es de primer orden; el PI permite ubicar los
  dos polos cerrados y el integrador compensa la ganancia variable de la esponja.
- Kd = 0 porque el promedio de una vuelta contiene ruido de ±20 RPM por los
  huecos desiguales. La derivada lo amplifica y la corrida A5 movió más el servo
  sin reducir el error.

Incluye la tabla experimental completa (1300 RPM, referencia lineal de 6 s,
RMSE en RPM con ref > 300):

| Corrida | Kp / Ki / Kd | RMSE | IAE | Servo movido | Saturado |
| --- | --- | --- | --- | --- | --- |
| 30 nov 23:05–23:10 | 0,010 / 0,004 / 0 | 11,6–15,2 | 58–65 | 138–162° | 34–38 % |
| A1 | 0,005 / 0,004 / 0 | 15,2 | 70 | 80° | 24 % |
| A2 | 0,003 / 0,004 / 0 | 16,1 | 64 | 64° | 0 % |
| A3 | 0,005 / 0,008 / 0 | 14,7 | 64 | 68° | 25 % |
| A4 | 0,005 / 0,002 / 0 | 15,9 | 67 | 96° | 25 % |
| A5 | 0,005 / 0,004 / 0,0005 | 17,3 | 67 | 138° | 29 % |
| Conf. 1 y 2 | 0,005 / 0,008 / 0 | 17,4 y 14,5 | 81 y 58 | — | 1 y 24 % |

La conclusión explica los saltos de 32° a 40° con Kp 0,010, el mayor error con
Kp 0,003, el sesgo con Ki 0,002/0,004 y su corrección con Ki 0,008. Kd agrega
movimiento. Las ganancias finales documentadas son **0,005 / 0,008 / 0**;
el recuadro no modifica los campos de la app.

### Selector de Ts

Ofrece **20 ms (predeterminado)** y **50 ms**. Solo cambia el análisis y no
configura el periodo real de la placa. El texto de muestreo de 50 Hz es la
referencia nominal documentada, no una lectura del periodo actual de la placa.

Todos los cálculos discretos reciben `ts`: C(z), su cero, α, G(z), polos de
planta y lazo cerrado, margen y escalón. El plano s permanece continuo.
Los retardos seleccionables representan 0, 40 y 120 ms; se convierten con
`d = round(retardo / Ts)` usando segundos. La etiqueta muestra d:

| Ts | 0 ms | 40 ms | 120 ms |
| --- | --- | --- | --- |
| 20 ms | 0 | 2 | 6 |
| 50 ms | 0 | 1 | 2 |

Con Kp = 0.005 y Ki = 0.008, los márgenes calculados a 50 ms son:

| Retardo | Suave | Medio | Fuerte |
| --- | --- | --- | --- |
| 0 ms | ×9.750 | ×4.504 | ×7.688 |
| 120 ms (d=2) | ×2.800 | ×1.268 | ×2.208 |

A 20 ms se preserva la equivalencia con `polos.py`, incluidos los nueve casos
punto/retardo, cero s = −1.6, cero z = 0.9689922481 y margen medio d=6 = 1.26824.

Se mantiene e = n − ref, G negativa, anti-windup documentado y Kd = 0.
La característica es `(z−1)(z−α)z^d + K(1−α)/p ((Kp+Ki Ts)z−Kp)`.
El margen replica el barrido ×1.02 hasta perder estabilidad o alcanzar 200;
es multiplicador, no dB, y se muestra ≥200 al alcanzar el límite. Las tres
raíces dominantes aparecen en tabla; el tooltip contiene todas las raíces y
α/G(z). El punto seleccionado también muestra α/G(z) numéricos en pantalla.

El escalón δref → δn usa L/(1+L), con condiciones iniciales cero, sin
anticipación, saturación, cuantización o ruido. Se admiten ganancias nulas y se
explican los polos cancelados que puede conservar la característica sin reducir.

## Superposición y recálculo comparativo

El selector abre una carpeta local con `eventos_*.csv`, `diagnostico_*.csv` y,
si existe, `metadatos.json`. Se reutilizan en lectura `revisar_captura` y `_epocas`
de `identificar_capturas.py`, y `leer_csv`/`numero` de `comparar_capturas.py`.
No se editan los módulos de Identificación. `_epocas` es API interna: comprobar
compatibilidad al reimplementar si cambia la segmentación existente.

Cada ensayo FIJO se separa por archivo, época de reinicio, inicio/fin y ángulo
único. La curva registrada conserva tiempo desde inicio y RPM real. Se excluyen
ensayos PID, ángulos ambiguos y datos ausentes; la etiqueta informa omisiones.
Las leyendas incluyen ángulo, archivo, ensayo y fuente. Cancelar conserva la
captura; cargar otra reemplaza la comparación y desactiva los polos nuevos.

Por corrida se ajusta exactamente la forma analítica:

`n(t) = (n0 + (a+c0)/p) exp(−p t) − (a+c0)/p`, `p = b+c1`.

a y b quedan fijos. Se seleccionan muestras finitas, t ≥ 0, RPM ≥ 100, sin
cambiar el origen al primer dato ni eliminar RPM repetidas. Se requieren al
menos cuatro tiempos distintos; una corrida insuficiente se conserva en la
superposición y se informa por qué no se ajustó.

El ajuste solo necesita NumPy, incluso con SciPy ausente: explora 600 valores
logarítmicos de p en [1e−6, 100] s⁻¹ y refina el mejor intervalo por sección áurea
(80 pasos). Para cada p resuelve mínimos cuadrados lineales para n0 y a+c0,
usando `expm1` para conservar precisión cerca de p=0. Se exige p positivo;
c0 y c1 no tienen restricciones de signo. Si el óptimo queda en un extremo se
indica en la captura. No se escriben parámetros, capturas ni tablas guardadas.

La tabla compara por corrida c0, c1, −p y exp(−p Ts), y los RMSE guardado/nuevo
sobre las mismas muestras seleccionadas. El guardado usa c0/c1 interpolados y
la primera RPM válida como n0; el nuevo ajusta también n0. La curva nueva se
dibuja punteada junto a cada corrida registrada. Si hay repeticiones del ángulo,
se muestran todas y una fila promedio aritmética de parámetros; su RMSE se
calcula sobre todas sus muestras conservando el n0 ajustado de cada corrida.

Con dos o más ángulos se calcula K entre vecinos a 800 RPM usando los promedios:
`K = Δ(c0+c1·800)/(Δθ/13)`. Se ordena de ángulo mayor a menor y se usa
`Δθ = θ_alto−θ_bajo`, equivalente al incremento positivo de u. La tabla muestra
el K nuevo y el guardado calculado con la misma diferencia de c0/c1 interpolados;
este K guardado secante es distinto de los tres K locales explícitos del diseño.

**Ver polos con valores nuevos** activa Controlador y agrega una tabla de polos
s/z de diseño y nuevos, y cruces `+` en los planos junto a los polos de diseño.
Hay un punto nuevo por ángulo, usando su promedio si se repite. Con varios
ángulos se asigna el K vecino cuyo centro esté más cerca del ángulo; con un
solo ángulo se conserva el K del punto de diseño más cercano. La tabla identifica
la procedencia de K. Esta regla también se explica en pantalla. El plano z
completo amplía sus límites para incluir los polos nuevos, aun si son inestables
y quedan lejos del círculo unitario. Cambiar Ts,
ganancias o retardo recalcula la comparación. No sustituye diseño, constantes,
escalón o márgenes de las tres filas originales.

## Validación y reimplementación

Para reimplementar: copiar el paquete y la ventana, integrar el botón y las
llamadas de sincronización en la principal, conservar el requisito de NumPy y
verificar la API de lectura de capturas y las revisiones de ganancias.
No se necesita modificar referencias, Identificación ni firmware.

Ejecutar desde la raíz:

```sh
QT_QPA_PLATFORM=offscreen MPLCONFIGDIR=/tmp/abs-matplotlib proyecto2/tarea2/herramientas/.venv/bin/python -m unittest discover -s proyecto2/tarea2/herramientas/pruebas -v
```

La suite de Análisis tiene **13 pruebas**. Incluye recuperación sintética de
c0/c1/n0 para tres plantas, filtro RPM/tiempo, margen a 50 ms con tolerancia 0.2,
escalón a ambos periodos contra estados independientes, K vecino, origen sin
placa y con confirmaciones antiguas, selector Qt, promedios, tablas sin columna
estirada, figuras y activación de polos nuevos sin modificar las constantes.
Conserva las regresiones contra `polos.py`/`validar.py` y la segmentación original.

Suite completa de herramientas: **115 pruebas, OK** (57.778 s), con Qt offscreen.
La primera ejecución en sandbox completó las 115 con un único error de permisos:
el socket local de la prueba HTTP. Se repitió fuera del sandbox con autorización.
Durante esa validación se detectó un fallo nativo de Qt durante la recolección
de widgets ocultos dejados por las pruebas. Las pruebas de Análisis ahora cierran,
procesan eventos y destruyen explícitamente sus ventanas mediante `deleteLater`
y `DeferredDelete` antes de ceder paso a las otras suites. Con esa limpieza, la
suite completa terminó correctamente, incluida Identificación y el ciclo HTTP.
No se modificaron módulos de Identificación para resolverlo.

Se revisaron visualmente la ventana y las figuras de polos mediante imágenes Qt
sin pantalla, con capturas sintéticas de dos ángulos y una repetición. Tras el
último ajuste de límites del plano z, se repitió la suite específica de Análisis:
**13 pruebas, OK** (18.348 s), incluida la visibilidad de polos nuevos lejanos.
Los registros de esta ejecución están en `/tmp/abs-analisis-pruebas-verificadas.log`
y `/tmp/abs-analisis-verificacion-final.log`. Las pruebas existentes de simulación
compilan su biblioteca en una carpeta temporal; no escriben en el firmware.
