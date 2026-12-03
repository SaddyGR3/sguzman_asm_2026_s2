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
| `analisis/experimentos.py` | Lectura FIJO/PID, referencia común, métricas, agrupación y factores de mejora; sin Qt ni escrituras. |
| `analisis/modelo.py` | Constantes, curvas, PI, polos, margen, escalón, selección de ganancias, ajuste NumPy y K entre ángulos vecinos. |
| `escritorio/ventana_analisis.py` | Modelo, Controlador y Experimentos, tablas, figuras Matplotlib con navegación, carga de captura y comparación temporal en memoria. |
| `escritorio/ventana.py` | Botón Análisis, instancia hija reutilizable, sincronización de ganancias y comprobación de origen confirmado. |
| `pruebas/test_analisis_experimentos.py` | Datos sintéticos, comparación con metricas_bloque.py, agrupación y flujos Qt de carga/selección/recarga automática. |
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

## Experimentos: criterio común y comparación FIJO/PID

La tercera pestaña **Experimentos** presenta el criterio de funcionamiento que
relaciona rapidez y precisión, sin duplicar la tabla de ajuste del controlador.
Una línea remite a **Fundamentación** en Controlador para el origen experimental
de las ganancias.

### Referencia, tramo y fórmulas

Se aplica a todas las corridas la referencia
`r(t) = max(0, n0·(1−t/T))`, con `n0 = RPM_INICIAL_X100/100` registrado en cada
ensayo y selector **T = 6 s (predeterminado) o 12 s**. Se usa la misma regla y
el mismo T para FIJO y PID, independientemente de la duración configurada o de
la referencia que la placa utilizó durante la captura. No se sustituyen n0 ni
las ganancias ausentes por valores actuales de la app.

Se evalúan muestras con `rpm_validada` finita y no negativa y `r(t) > 300 RPM`.
Es el campo filtrado que usa `metricas_bloque.py`; no se añaden los filtros de
Identificación ni se descartan lecturas por `pid_estado`. Debajo de 300 RPM una
vuelta dura 200 ms, la lectura se retrasa, el freno máximo ya no alcanza la recta
y el modelo deja de valer. La explicación aparece en el recuadro de criterio.

Con `e = n−r`:

- **RMSE = √(promedio de e²)**, en RPM.
- **IAE = Σ|eᵢ|·Δtᵢ**, en RPM·s, con los intervalos reales entre muestras válidas
  seleccionadas. Se usan rectángulos por derecha: `Δtᵢ = tᵢ−tᵢ₋₁` y el primer
  Δt es cero. No se extrapola antes de la primera ni después de la última
  seleccionada. Los huecos aportan su duración real entre puntos válidos.
- **Error medio = promedio de 100·|e|/r**, en %.
- **Sesgo = promedio de e**, en RPM.
- **Cumple si error medio < 3 %**, estrictamente. Se marca ✓ o ✗ en cada fila;
  sin muestras evaluables o sin n0 queda —. No se añaden umbrales de tiempo a
  esta regla: la rapidez observada se presenta con la última lectura y el fin.

La última lectura válida usa todas las RPM válidas de la corrida, aun fuera del
tramo evaluado; se muestra su tiempo de ensayo en segundos y el evento de fin.
Solo PID informa saturación `100·N(u_aplicada ≥ 0.999)/N evaluadas` y movimiento
del servo `Σ|Δθ|` sobre todos los eventos SERVO_CMD del ensayo, también fuera del
tramo de métricas. Se incluye la liberación si está emitida antes del evento de
fin, como en el script de referencia. Si falta u en alguna muestra seleccionada,
la saturación queda —; si faltan órdenes, el movimiento queda —.

También se cuentan eventos individuales `MEDICION_PULSO_RECHAZADO` y
`MEDICION_PULSO_FUSIONADO` (y sus variantes sin el prefijo MEDICION_). Su valor
representa periodo u otro diagnóstico, no un contador para sumar. La ausencia de
eventos se muestra como —; no se interpreta como cero pulsos rechazados.
`PID_LECTURA_RECHAZADA_RPM` no se confunde con un pulso rechazado.

### Lectura y presentación

**Cargar captura** abre la misma clase de carpeta local que Superponer captura,
pero incluye FIJO y PID. La lectura se implementa en `analisis/experimentos.py`
y reutiliza `leer_csv`, `numero` y `epocas` de `comparar_capturas.py`; no requiere
cambios en Identificación. Conserva corridas incompletas o sin diagnóstico con
sus campos ausentes explícitos. Una carpeta sin inicios produce un mensaje y
no reemplaza la carga anterior. Cancelar conserva la captura.

Los archivos se ordenan por sufijo numérico (eventos_2 antes de eventos_10).
Se separan archivos, épocas de reinicio, inicio y fin; si falta un fin, el
siguiente inicio limita el ensayo anterior. Las ganancias confirmadas por
eventos se arrastran dentro del archivo y se vacían al cambiar de época; n0
siempre se exige por ensayo. El tiempo preferido es `tiempo_ensayo_ms/1000`,
como en el script de referencia; si falta, se usa tiempo desde el evento de
inicio. Se rechazan tiempos de diagnóstico repetidos o desordenados.

La tabla incluye número, configuración FIJO/ángulo o PID/Kp/Ki/Kd, n0, métricas,
saturación, servo, última lectura, fin, marca de cumplimiento y pulsos. El número
tiene un tooltip con archivo, época e inicio para distinguir números repetidos.
Para clasificar el ángulo FIJO se excluyen órdenes en el instante del fin,
pues la liberación a 45° puede publicarse antes del evento de fin con el mismo
tiempo. Si realmente hay varios ángulos dentro del ensayo se muestran todos.

Se selecciona la última fila al cargar. Elegir otra fila muestra tres gráficas:
velocidad medida y referencia común con línea en 300 RPM, error en el tramo
evaluado y ángulo por eventos SERVO_CMD. Si faltan eventos se representa
`45−13u_aplicada` como ángulo equivalente y se indica en la leyenda. **Ver todas**
superpone las corridas: FIJO azul, PID naranja y las referencias comunes grises
(una por n0 distinto). Una figura de barras muestra el RMSE de cada corrida
con los mismos colores; las corridas no evaluables se rotulan sin datos.
Cambiar T recalcula métricas, agrupaciones, mejora y figuras, sin releer serial.

### Grupos y mejora

La tabla de comparación agrupa FIJO por ángulo y PID por sus ganancias, y
separa los perfiles ~1100 y ~1300 RPM. Se asigna al perfil más cercano si n0
está a no más de 100 RPM; otras velocidades y n0 ausente se muestran aparte.
Cada grupo informa total, evaluables, media ± desviación estándar **muestral**
(ddof=1) de RMSE, IAE, error medio y última lectura, y cuántas corridas cumplen.
Con una sola observación la desviación queda —; los datos ausentes no se
convierten en cero.

La línea inferior calcula para cada velocidad
`mejora = RMSE medio FIJO / RMSE medio PID`, reuniendo las configuraciones de
cada tipo y dando el mismo peso a cada corrida evaluable. No promedia las
medias de grupos con diferente tamaño. Si falta uno de los tipos, no inventa
comparación; si PID tiene RMSE cero y FIJO positivo, muestra infinito. Un factor
mayor que uno indica menor RMSE del PID sobre la referencia común.

### Recarga desde la sesión actual

`VentanaBanco._actualizar_analisis` pasa el estado existente a
`VentanaAnalisis.actualizar_sesion`. Si Análisis está visible y aparece un nuevo
evento de fin, se recarga `estado['carpeta']` y se selecciona la última corrida.
No cambia la pestaña activa ni el T elegido. Se identifica el fin por carpeta,
id de evento, tipo y número, evitando recargar en cada actualización periódica.
También admite el resumen existente de ensayo como respaldo si el evento ya
salió de la cola de estado.

Al estar oculta se registra el último fin observado sin cargar archivos. Abrir
la ventana no vuelve a interpretar un fin antiguo como un ensayo nuevo. No se
agrega ningún temporizador, lector, consulta a placa o comando. Como el evento
puede publicarse antes del flush de CSV, se permiten hasta tres intentos en
las actualizaciones existentes, verificando tipo y número del último fin leído.

## Validación y reimplementación

Para reimplementar: copiar el paquete y la ventana, integrar el botón y las
llamadas de sincronización en la principal, conservar el requisito de NumPy y
verificar la API de lectura de capturas y las revisiones de ganancias. Agregar
`analisis/experimentos.py`, construir la tercera pestaña y pasar el estado a
`actualizar_sesion` desde la sincronización de Análisis.
No se necesita modificar referencias, Identificación ni firmware.

Ejecutar desde la raíz:

```sh
QT_QPA_PLATFORM=offscreen MPLCONFIGDIR=/tmp/abs-matplotlib proyecto2/tarea2/herramientas/.venv/bin/python -m unittest discover -s proyecto2/tarea2/herramientas/pruebas -v
```

La suite previa de Modelo/Controlador conserva sus **13 pruebas** (la de apertura
ahora comprueba tres pestañas). Incluye recuperación sintética de
c0/c1/n0 para tres plantas, filtro RPM/tiempo, margen a 50 ms con tolerancia 0.2,
escalón a ambos periodos contra estados independientes, K vecino, origen sin
placa y con confirmaciones antiguas, selector Qt, promedios, tablas sin columna
estirada, figuras y activación de polos nuevos sin modificar las constantes.
Conserva las regresiones contra `polos.py`/`validar.py` y la segmentación original.

Validación previa de Modelo/Controlador: **115 pruebas, OK** (57.778 s), con Qt offscreen.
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


### Validación de Experimentos

Se agregan **11 pruebas** en `test_analisis_experimentos.py`:
error constante conocido y tiempos irregulares para RMSE/IAE/error medio/sesgo,
filtro estricto ref > 300, RPM inválidas, cumplimiento por debajo y en el umbral
de 3 %, n0 ausente, T común, saturación y movimiento, grupos con desviación
muestral, mejora por perfil, lectura FIJO/PID, reinicios y límites incompletos,
comparación contra el script original y flujos Qt de selección/todas/cancelación
y recarga desde la principal, incluido el evento publicado antes del flush.

La carpeta solicitada `20261201_213658_271326` **no existe localmente**. Se dejó
una prueba condicional que, si está disponible, verifica las seis corridas
FIJO/PID y RMSE 46.7, 18.1, 42.9, 20.8, 36.0 y 20.1, con tolerancia 0.5 RPM.
En esta copia esa prueba se omite explícitamente; no se afirma haber validado
esos seis valores.

Sí se ejecutó `metricas_bloque.py` sin modificarlo sobre la captura real local
`20261201_014024_313599/serial.txt` y se contrastó con sus CSV. Coinciden RMSE,
sesgo (al redondeo del script, tolerancia 0.051 RPM) y última lectura:

| Ensayo | Tipo | RMSE calculado (RPM) | RMSE del script | IAE con intervalos reales (RPM·s) |
| --- | --- | --- | --- | --- |
| 15 | PID | 22.555 | 22.6 | 73.705 |
| 16 | FIJO 35° | 54.265 | 54.3 | 173.401 |
| 17 | PID | 15.762 | 15.8 | 61.919 |

El IAE no replica la constante 0.1 s del script: usa los intervalos reales con
la convención indicada en pantalla. Se revisó visualmente la nueva pestaña,
las tres gráficas superpuestas y las barras con esta captura.

Suite completa de esta ampliación: **126 pruebas ejecutadas, OK (1 omitida)**,
42.827 s; 125 pruebas pasaron. La única omitida es la captura solicitada que no
existe localmente. Registro: `/tmp/abs-experimentos-suite-completa.log`.
La ejecución previa en sandbox terminó con el único error del socket HTTP local;
se repitió fuera del sandbox con autorización y pasó también esa prueba.
No se usó git, no se modificaron firmware, referencias ni módulos de
Identificación, y no se abrió ningún puerto serial real.
