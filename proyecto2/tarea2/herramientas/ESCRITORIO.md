# Aplicación de escritorio del banco de frenado

La ventana nativa conserva la conexión serial, simulación, gráficas, ciclos automáticos y captura del banco. Usa PySide6 y comparte la clase Banco con el panel anterior. No abre navegador ni servidor HTTP. La ESP32 sigue ejecutando la medición y el control. Para usar el corte actual a 1400 RPM y el inicio a 1300 RPM hay que cargar el firmware actualizado a la placa.

## Abrir con un archivo Python

Desde cualquier carpeta puedes ejecutar este comando en fish.

```fish
python3 '/home/saddygr/Documentos/GitHub/sguzman_asm_2026_s2/proyecto2/tarea2/herramientas/banco_frenado.py'
```

Si estás dentro de herramientas, basta con `python3 banco_frenado.py`. El archivo también tiene permiso de ejecución para usar `./banco_frenado.py`.

El arranque comprueba PySide6, pyserial y Matplotlib. Si el Python elegido no los tiene, utiliza el entorno `.venv` de esta carpeta. Si todavía no existe un entorno preparado, lo crea e instala `requirements-escritorio.txt`. La primera instalación puede necesitar internet y permisos de escritura en herramientas. No instala paquetes globales. No hace falta activar el entorno a mano.

En GNOME, si el esquema local de `xsettings` carece de la clave `antialiasing`, el lanzador aparta el complemento de tema GTK incompatible de Qt durante esta ejecución. Conserva los complementos necesarios para abrir la ventana y no modifica la configuración del sistema.

`python3 banco_frenado.py --comprobar` verifica el entorno sin abrir una ventana. `--sin-instalar` impide preparar paquetes nuevos. La simulación también necesita `g++` para compilar temporalmente el cálculo PID y la conversión angular del firmware.

## Conectar la ESP32

1. Cierra la conexión del panel anterior y el monitor de PlatformIO para liberar el USB.
2. Selecciona ESP32. La búsqueda periódica omite los puertos ttyS del sistema y elige automáticamente un único USB. Si hay varios, debes elegir. El campo sigue permitiendo un puerto manual.
3. Pulsa Conectar ESP32. Buscar puertos no los abre ni inicia el motor. Abrir la conexión puede reiniciar la placa.
4. Pulsa Consultar estado. Las órdenes y respuestas aparecen en Eventos y órdenes.
5. Elige duración y ángulo, por ejemplo seis segundos y 30 grados, y pulsa Iniciar ciclo fijo. Con el firmware actualizado, el motor corta a 1400 RPM y el freno inicia al bajar a 1300 RPM. La referencia lineal o exponencial se escala con las RPM medidas en ese instante.

Los botones Encender motor y Apagar motor están en Control manual y calibración. Se conserva el campo para otros comandos y el diagnóstico GPIO34. El ensayo automático mantiene el rango de 15 a 45 grados y la calibración manual conserva de 0 a 90 grados. Las ganancias físicas se configuran desde **Ganancias PID** o **Ganancias por regiones** entre ensayos y requieren confirmación de la ESP32.

## Probar sin maqueta

Selecciona Simulación e Iniciar simulación. También puedes abrir directamente esa fuente con `python3 banco_frenado.py --simulacion`. Esta opción conecta la planta ficticia, pero no inicia el motor de la maqueta.

Se mantienen los controles de RPM objetivo y ganancias de ejemplo, las referencias lineal y exponencial normalizada, el ciclo libre, el fijo y el PID simulado. Selecciona una de las dos figuras y pulsa Aplicar figura entre ensayos. La figura activa se muestra y su selección se bloquea durante el ensayo. Las capturas antiguas con coseno todavía se pueden leer.

## Gráficas y diagnóstico

La ventana muestra velocidad, referencia, error, acción solicitada, limitada y aplicada, orden al servo y términos P, I y D. La velocidad cruda queda oculta inicialmente para que sus picos no compriman la escala de la curva validada; puede activarse con la casilla «Mostrar velocidad cruda». Los intervalos sin medida válida no se rellenan. El cero estimado tras un segundo sin pulsos conserva su indicación y no sustituye una medición del PID.

Al iniciar un ciclo PID físico desde reposo, la app envía primero la figura seleccionada, después la duración y finalmente la orden de ensayo. Si el equipo ya está preparando o frenando, solo permite armar el PID cuando la figura seleccionada coincide con la última confirmada por la ESP32.

Puedes elegir una ventana de 15, 30, 60 o 300 segundos, consultar puntos con el puntero y exportar la gráfica de velocidad a PNG. Pausar vista congela gráficas y tarjetas, pero la captura, el estado de conexión y los eventos siguen actualizándose. Reanudar recupera la vista actual.

Las pestañas inferiores contienen señal y temporización, eventos y órdenes y las últimas llamadas del sensor GPIO34. Los registros completos permanecen en los CSV y en serial.txt.

## Captura y cierre

Los archivos se guardan automáticamente en `proyecto2/tarea2/capturas/escritorio/reales` o `simuladas`, dentro de una carpeta nueva por conexión. El botón Abrir carpeta de captura muestra su ubicación. `--salida` permite elegir otra carpeta.

Se conservan los formatos de datos_1.csv, eventos_1.csv, diagnostico_1.csv, sensor_1.csv, serial.txt y metadatos.json. Los metadatos identifican la interfaz como escritorio. Desconectar cierra los archivos y no exige alcanzar cero.

Si se intenta cerrar o desconectar con una prueba física o motor ordenado activo, la ventana ofrece cancelar primero. Después de aceptar, espera una confirmación nueva del firmware y una muestra con motor apagado antes de cerrar la captura. Si no llega, deja la ventana abierta y muestra el problema. Si se perdió la conexión con un último estado activo, indica que no puede confirmar la parada y permite volver o cerrar explícitamente. No afirma que la placa se haya detenido por cerrar una ventana.

Las aperturas y cierres de fuente, la búsqueda USB y la compilación de la simulación se hacen en hilos para mantener la ventana disponible. El panel web y el modo terminal anteriores siguen disponibles para comparar o volver al funcionamiento anterior. No deben abrir a la vez el mismo puerto USB.

## Verificación

Las pruebas de escritorio usan Qt fuera de pantalla y puertos simulados. Comprueban el ciclo completo de la planta ficticia, CSV con descenso libre, exportación PNG, pausa, selección de puerto, recuperación de errores y confirmación de cancelación. No certifican una nueva prueba física del motor o del sensor.

## Ganancias por regiones de velocidad

En **Ganancias por regiones**, ajustar umbral, histéresis y Kp/Ki/Kd de velocidad alta y baja con la ESP32 conectada y el ensayo detenido. **Guardar regiones** desactiva el modo regional, envía los ocho valores y deja visibles las confirmaciones de la placa. Cuando coincidan con los campos, pulsar **Activar regiones**. **Usar ganancias fijas** vuelve al juego Kp/Ki/Kd de **Ganancias PID**. La selección regional no se aplica a la simulación.

La primera configuración muestra el preset experimental de 800 ± 50 RPM: alta 0,005/0,004/0 y baja 0,005/0,008/0 (Kp/Ki/Kd). La sintonía, las corridas físicas y sus límites están descritos en [la guía de ganancias por regiones](../../documentos/GUIA_GANANCIAS_POR_REGIONES.md).

## Comparar periodos de cálculo del PID

La ESP32 admite 20 ms y 50 ms. En Ganancias PID, elegir Periodo de cálculo y pulsar Enviar periodo con el ensayo detenido. La etiqueta Confirmado ESP32 muestra el valor que respondió la placa. Cambiar el selector no cambia la ESP32 hasta enviar la orden y recibir su confirmación.

El periodo se conserva entre ensayos y al cambiar ganancias. Al reiniciar la placa vuelve a 20 ms. La aplicación consulta el periodo al conectar y después del arranque USB. Requiere el firmware actualizado. La simulación conserva su cálculo de 20 ms y no admite este selector.

1. Confirmar 20 ms y realizar una corrida. Conservar la carpeta de captura.
2. Confirmar 50 ms y repetir con las mismas ganancias, curva, duración y perfil de velocidad inicial.
3. Abrir Comparar capturas PID, en Captura automática. Elegir ambas carpetas y el ensayo de cada una. Una carpeta puede contener varios ensayos.

El comparador funciona sin conectar la placa. Muestra referencia y velocidad, MAE, RMSE, cobertura válida y el resultado de cada ensayo. MAE es el promedio del error absoluto. RMSE da más peso a los errores grandes. Ambos errores se calculan sobre los mismos instantes válidos de las dos corridas, dentro del tramo temporal común y de la duración de referencia.

Para alinear registros de aproximadamente 100 ms se usa una cuadrícula común de 100 ms y la fila más cercana a no más de 55 ms. No se interpolan velocidades, no se reutiliza una fila y no se rellenan huecos con cero. Se excluyen mediciones antiguas, no finitas y rechazadas por el PID. La cobertura individual indica qué fracción de esa cuadrícula tiene datos válidos y la conjunta qué fracción es válida en ambas. El error mostrado puede diferir del porcentaje de la pantalla en vivo, que usa otra ventana de evaluación.

Se avisa si cambian otras condiciones registradas, si falta configuración o si hubo fallo o cancelación. Las capturas antiguas sin periodo nominal se muestran como Sin registrar, sin inferirlo de los intervalos de diagnóstico. Las capturas reales y simuladas no se mezclan. El montaje físico y la equivalencia de modelos entre versiones deben comprobarse por separado.

Cada ensayo PID registra su periodo, ganancias, curva, duración y velocidad inicial en eventos_*.csv. Al terminar registra el número de cálculos, los intervalos mínimo y máximo, los periodos omitidos y el tiempo máximo de cálculo. Ese resumen considera todos los cálculos durante el ensayo, mientras que diagnostico_*.csv conserva su frecuencia de aproximadamente 100 ms. Las pausas por medición inválida se revisan también en el diagnóstico, pues suspenden el cálculo del PID.

La interfaz fue comprobada con señales y puertos simulados. La validación del comportamiento del freno a ambos periodos requiere ensayos físicos.

## Ronda automática de 20 y 50 ms

En Ganancias PID, Iniciar ronda · 20 ms y 50 ms ejecuta una pareja de ensayos y abre su comparación al terminar. Se usan las ganancias y el perfil de velocidad confirmados por la ESP32, junto con la curva y duración seleccionadas. Si los campos de ganancias o velocidad tienen cambios sin confirmar, primero hay que enviarlos.

1. Conectar la ESP32 con el firmware que admite periodo20 y periodo50. Esperar las confirmaciones y el diagnóstico reciente, con ensayo detenido y motor apagado.
2. Elegir curva y duración. Pulsar Iniciar ronda · 20 ms y 50 ms.
3. La aplicación envía la configuración de 20 ms y espera la confirmación de periodo, curva, duración, perfil y las tres ganancias antes de ordenar el ciclo automático.
4. Después del final de la primera corrida, espera al menos tres segundos continuos con motor apagado, estado finalizado y baja velocidad o parada inferida compatible con las mediciones.
5. Confirma la misma configuración con 50 ms y ejecuta el segundo ciclo. Al recibir su final y un diagnóstico de estado finalizado con motor apagado, abre los resultados de ambos ensayos.

Para continuar tras la primera corrida se admite medición reciente de hasta 100 RPM, o ausencia de señal de al menos un segundo con una última medición confiable de hasta 350 RPM. Este segundo criterio es una parada inferida. No mide cero ni permite distinguir por sí solo una parada de todas las posibles averías del sensor. Si no se cumple un criterio estable dentro de quince segundos, la ronda se interrumpe.

Durante la ronda se bloquean órdenes que cambien el ensayo. Cancelar y liberar freno sigue disponible. Un fallo, cancelación, reinicio de la placa, confirmación incompatible, espera agotada o pérdida de diagnóstico durante más de 1,5 segundos interrumpe la secuencia y solicita cancelar. También se eliminan las órdenes pendientes para evitar un arranque posterior. Si la UART ya no funciona, la aplicación no puede garantizar la recepción de esa cancelación. Una ronda interrumpida no se reanuda al reconectar.

La captura continúa en una sola carpeta. Los dos ensayos conservan sus números y tiempos de inicio. ronda_periodos_*.json identifica la pareja, sus condiciones, el criterio de continuación y el estado final. comparacion_ronda_*.json guarda las métricas y avisos obtenidos al completar la ronda. Ver resultados de ronda permite abrirlos de nuevo durante la sesión. Si falta medición común suficiente, se informa el problema y se conservan las capturas para revisión.

Se realizan dos corridas, no las doce de la comparación obligatoria ni un estudio de repetibilidad completo. El estado físico de la esponja y del montaje puede variar entre corridas aunque la configuración sea la misma. La ronda requiere ESP32 y su flujo se ha comprobado con UART y planta simuladas. Su funcionamiento físico sigue pendiente.


## Revisar capturas para identificación

En Captura automática, abre **Identificación · revisar capturas**. Funciona sin conectar la ESP32. Agrega una carpeta de captura o una carpeta con capturas como subcarpetas inmediatas. Puedes agregar más carpetas y limpiar la lista sin modificar los archivos originales.

La tabla muestra cada ensayo por archivo, número y época del reloj, con tipo, ángulo, RPM iniciales, duración programada, cantidad de mediciones conservadas y resultado de la revisión. Selecciona una fila para ver la duración registrada, la terminación, los motivos de rechazo y la gráfica del tramo conservado.

Esta primera versión prepara ensayos de giro libre y frenado con ángulo fijo. Los ensayos PID aparecen con un motivo de exclusión. La pestaña Modelo permite ajustar parámetros y comprobar predicciones con corridas reservadas. La misma ventana también permite adquirir una ronda de seis corridas con la ESP32.

Los filtros iniciales conservan mediciones entre 150 y 1300 RPM cuyos intervalos comiencen después de 0,5 s. Son límites de trabajo modificables, no una banda física certificada. Cambia los filtros y pulsa **Volver a revisar**. Se necesitan al menos tres mediciones únicas para superar esta revisión mínima. Esto no garantiza que haya suficiente información para identificar un buen modelo.

Las capturas nuevas declaran las ventanas por vuelta y cuántos intervalos promedia cada medición. Si una captura antigua no registra las ventanas, el lector de esta ventana usa las 6 ventanas por vuelta del montaje actual y lo indica en los avisos. El dato registrado en una captura tiene prioridad. El formato antiguo sin MEDICION_INTERVALOS se interpreta como un intervalo entre marcas, siguiendo el lector MATLAB existente.

Cada medición conserva el periodo observado y el inicio, final y centro de su ventana temporal. Se eliminan las repeticiones de un mismo contador de pulsos y se comprueba su coherencia. Las RPM no se interpolan ni se reemplazan las mediciones inválidas por cero. Los ensayos y reinicios se mantienen separados.

Se señalan finales ausentes, cancelaciones, fallos, huecos de diagnóstico mayores de 150 ms, motor encendido, pérdidas de cola, cambios de ángulo, contadores incoherentes y diferencias entre las RPM y el periodo del sensor. La liberación del servo posterior al último diagnóstico del ensayo no se confunde con un cambio de ángulo durante el tramo observado. Un final por duración sin señal permite revisar el tramo válido y advierte que no confirma velocidad cero. Las capturas simuladas se identifican como tales.

**Utilizable** significa que el registro supera estas comprobaciones. El montaje, el ángulo de liberación y las condiciones físicas deben corresponder a los del ensayo que se quiere modelar. La columna Uso permite seleccionar dos corridas de ajuste y una reservada por condición para la pestaña Modelo.


## Ajustar el modelo de identificación

En la pestaña **Capturas**, usa la columna **Uso** para asignar exactamente dos corridas a **Libre · ajuste**, una a **Libre · reservada**, dos a **Freno · ajuste** y una a **Freno · reservada**. Las demás pueden quedar en **No usar**. Cada una de las seis debe ser un ensayo distinto y superar la revisión del registro.

En **Modelo**, confirma el ángulo que libera el freno y el ángulo fijo que quieres caracterizar. Los valores iniciales son 45° y 35°. El programa comprueba que las órdenes registradas correspondan a esos ángulos. Pulsa **Ajustar modelo**. El cálculo se ejecuta en segundo plano y no envía comandos a la ESP32.

El giro libre se aproxima mediante `dn/dt = -a - b*n`. El término `a` representa una desaceleración constante en RPM/s y `b` representa la parte que depende de la velocidad, en 1/s. Para el ángulo de frenado se usa `dn/dt = -a - b*n - c`. El coeficiente `c` es el frenado adicional de ese ángulo, también en RPM/s. Se ajustan primero `a` y `b` con las dos corridas libres. Después se mantienen fijos para estimar `c` con las dos corridas de freno.

Se usa la intersección de las bandas de RPM observadas en las cuatro corridas de ajuste. Debe tener un ancho mayor de 10 RPM. Las dos reservadas no eligen esa banda ni los parámetros. La misma banda se aplica a las seis corridas y debe dejar al menos tres mediciones y 0,25 s de tramo en cada una. La tabla de resultados muestra cuántas mediciones se conservaron respecto de las disponibles tras la revisión. La comprobación solo describe ese tramo común.

El modelo calcula el promedio de su velocidad sobre cada ventana real del sensor. No compara directamente ese promedio con una velocidad instantánea en el centro de la ventana. La primera ventana conservada de cada corrida fija su condición inicial. Las predicciones siguientes se calculan sin corregirlas con las medidas posteriores. Se excluye esa primera ventana del MAE, RMSE y error máximo.

La pantalla muestra los tres coeficientes, la banda, las métricas de las seis corridas y una gráfica seleccionable por ensayo. Las corridas reservadas se identifican por separado. Las advertencias señalan pocas mediciones, parámetros en cero y ajustes que no distinguen bien valores cercanos de `b`. Son advertencias numéricas exploratorias, no intervalos de confianza ni una certificación del ajuste.

El cálculo usa solo la biblioteca estándar de Python. Para cada valor de `b` resuelve `a` por mínimos cuadrados, con restricción no negativa. Busca `b` entre cero y 5 1/s mediante una exploración inicial y refinamiento local. Rechaza un óptimo en el límite superior. El término `c` también debe ser no negativo. Se permiten los límites de desaceleración constante y rozamiento solo dependiente de la velocidad. Se rechazan mezclas de fuentes, distintas configuraciones del sensor, bandas sin solapamiento y predicciones que alcanzan velocidades no positivas dentro de las ventanas observadas.

Cambiar los ángulos o las corridas de ajuste descarta el modelo mostrado. Cambiar únicamente las reservadas conserva los parámetros fijos para volver a comprobarlos. Cambiar filtros exige volver a revisar las capturas y asignar sus usos otra vez. Guardar resultados conserva un paquete portable. Abrir resultados guardados recupera los datos, las gráficas y el modelo sin volver a ajustar. No se cambia el firmware, sus ganancias ni su tabla de frenado.

El modelo cubre los dos ángulos y la banda indicados. No identifica otros ángulos ni predice la parada completa. El usuario debe confirmar que las seis corridas pertenecen al mismo montaje físico. Que los archivos tengan la misma configuración del sensor no prueba por sí solo esa equivalencia.


## Capturar una ronda de identificación

Conecta la ESP32 desde la ventana principal y abre **Identificación · revisar capturas**. En la pestaña **Modelo**, confirma el ángulo de frenado. Para la ronda física debe ser un ángulo entero entre 32° y 44°. La liberación se mantiene en 45°, de acuerdo con el firmware actual.

En **Capturas**, configura las duraciones de **Giro libre** y **Con freno** y selecciona el perfil de inicio de 1300 o 1100 RPM. Las duraciones iniciales son 20 y 10 segundos y se pueden cambiar entre 1 y 30 segundos. Son valores iniciales de trabajo, pendientes de comprobar con la maqueta.

Pulsa **Iniciar seis corridas**. La aplicación confirma la duración y el perfil antes de cada corrida y usa auto_fijo45 para las tres primeras y auto_fijo seguido del ángulo elegido para las tres restantes. No utiliza PID para obtener estas capturas. Las dos primeras de cada grupo quedan destinadas al ajuste y la tercera a comprobación reservada, antes de conocer sus resultados.

La ronda exige diagnóstico reciente, motor apagado, ensayo detenido y diagnóstico GPIO desactivado al iniciarse. No puede ejecutarse junto a la ronda de periodos. Durante su ejecución se bloquean los cambios de configuración y los inicios manuales. **Cancelar ronda**, **Cancelar** y **Motor apagado** interrumpen la secuencia y solicitan cancelar al firmware. Cerrar únicamente la ventana de identificación deja la ronda en curso. La ventana principal conserva la cancelación y muestra que hay una identificación activa.

Cada inicio debe confirmar el ángulo armado y los metadatos de seis ventanas con medición de vuelta completa. El diagnóstico del ensayo debe indicar modo fijo, motor apagado, ángulo correcto y ninguna pérdida de cola. La duración registrada al inicio y el final observado deben corresponder a los valores previstos. El tiempo del final puede diferir hasta 250 ms. Un fallo, cancelación, reinicio, confirmación incompatible, pérdida de diagnóstico o espera agotada interrumpe la ronda.

Entre corridas se espera motor apagado y modo finalizado. Se requieren tres segundos estables con una medición reciente de hasta 100 RPM o con parada inferida. La inferencia exige ausencia de señal durante al menos un segundo y una última lectura reciente de hasta 350 RPM. Ese criterio se guarda como PARADA_INFERIDA y no se presenta como velocidad cero medida. La espera entre corridas tiene un máximo de 60 segundos. Las confirmaciones tienen cinco segundos de margen, la preparación automática hasta 85 segundos y el ensayo su duración más siete segundos. Un hueco de diagnóstico mayor de 1,5 segundos interrumpe la secuencia.

Las seis corridas quedan en los CSV de la conexión actual. El archivo ronda_identificacion_*.json guarda configuración, progreso, motivo de interrupción y las identidades por archivo, época del reloj, número e inicio. También conserva los usos de ajuste y reserva y el criterio para reanudar. El registro se actualiza mediante reemplazo de un archivo temporal. Si falla el guardado, se detiene la secuencia y se solicita cancelar.

Después del sexto final se espera diagnóstico de motor apagado y modo finalizado. La ronda se completa tras escribir la última fila CSV, sin afirmar que el disco haya alcanzado velocidad cero. La aplicación carga automáticamente las seis corridas en la ventana de identificación y asigna sus usos. **Abrir las seis capturas** permite volver a cargarlas mientras se conserva el estado de esa ronda. Se mantienen los filtros de revisión elegidos. Una corrida que no supera la revisión aparece con sus motivos y no se asigna al ajuste.

Revisa las capturas y pulsa **Ajustar modelo** cuando las seis sean utilizables. El ajuste no se dispara automáticamente. La prueba con UART ficticia verifica la secuencia y los archivos, pero las duraciones, el contacto del servo, las RPM de inicio y las esperas deben comprobarse con la maqueta. Una interrupción física de UART puede impedir que el dispositivo reciba cancelar. La aplicación no afirma una parada confirmada en ese caso.


## Comprobar las corridas reservadas

Después de **Ajustar modelo**, la tabla superior de la pestaña **Modelo** resume el giro libre y el frenado fijo reservados. Muestra el RMSE de las dos corridas de ajuste de cada condición y el MAE, RMSE y error máximo de la reservada. El RMSE de ajuste se combina ponderando por la cantidad de errores evaluados. Las mediciones usadas indican cuánto del tramo revisado quedó dentro de la banda común.

El ajuste y la comprobación son operaciones separadas en el programa. El modelo conserva los parámetros, la banda y sus cuatro corridas de ajuste. **Comprobar reservadas** evalúa las dos corridas actualmente marcadas como reservadas con esos mismos parámetros. No vuelve a estimar a, b o c y no elige una banda nueva. Si cambias solo una reservada, el modelo sigue disponible. Cambiar una corrida de ajuste, un ángulo o los filtros descarta el modelo y exige ajustar de nuevo.

La selección bajo la tabla permite ver cada corrida. Se muestran la velocidad medida, la predicción y una segunda gráfica con el error del modelo respecto de la medida. Un error positivo significa que el modelo predice más RPM. La primera ventana fija la condición inicial, queda fuera de la gráfica de errores y no se incluye en las métricas. Los errores siguientes describen una predicción sin correcciones con las medidas posteriores.

La aplicación no declara aprobado o rechazado por un umbral inventado. Los errores y la cobertura permiten valorar el ajuste. La tolerancia admisible debe decidirse según el ensayo y comprobarse con la maqueta. Las dos corridas reservadas continúan siendo independientes del ajuste de coeficientes.


## Guardar y volver a abrir resultados

Pulsa **Guardar resultados** y elige una carpeta. Se crea una subcarpeta nueva llamada identificacion_ seguida de fecha, hora y un identificador. No sobrescribe resultados anteriores. El paquete se publica cuando termina de escribirse. Si ocurre un fallo, se elimina su carpeta temporal y el resultado permanece en la ventana para volver a intentar guardarlo.

El paquete incluye estos archivos.

| Archivo | Contenido |
|---|---|
| modelo.json | Modelo fijo, condiciones, filtros disponibles, identidades originales, datos revisados, predicciones, métricas y advertencias |
| metricas.csv | Métricas, usos e identidades de las seis corridas |
| RESUMEN.md | Explicación breve del modelo, comprobación reservada y enlaces a las gráficas |
| manifest.json | Huellas SHA-256 de los archivos exportados |
| corrida_01 a corrida_06 | Datos revisados en mediciones.csv, predicciones con indicador de evaluación en predicciones.csv y gráficas de predicción y error en PNG y SVG |

Las gráficas se exportan con Matplotlib en segundo plano. El cálculo de coeficientes mantiene sus operaciones con la biblioteca estándar. Se añade Matplotlib a requirements-escritorio.txt y a la comprobación del lanzador banco_frenado.py para que el entorno local lo prepare cuando haga falta. No se instala ningún paquete global desde la aplicación.

Para recuperar el trabajo, pulsa **Abrir resultados guardados** y selecciona modelo.json. Ese archivo incorpora los datos necesarios para recuperar las seis corridas, sus usos y los resultados aunque las carpetas originales estén en otra computadora. Se mantienen las identidades originales como procedencia y no se intenta abrir esos archivos. Las gráficas de la ventana se dibujan a partir de los datos incorporados. Cuando las seis corridas conservan los mismos filtros registrados, la ventana también los restaura.

La reapertura comprueba la versión, la huella del resultado y su coherencia con el modelo fijo. Vuelve a calcular las predicciones reservadas y las métricas para comprobarlas, pero no reajusta coeficientes. Se admite una diferencia numérica mínima entre plataformas. El manifest conserva las huellas de los archivos acompañantes y no sustituye esta comprobación del archivo modelo.json.

Puedes compartir toda la carpeta para consultar el resumen, los CSV y las imágenes sin ejecutar la aplicación. También puedes compartir solo modelo.json para abrirlo en otra instalación de la aplicación. Los datos incluidos son los conservados después de la revisión, no una copia de todos los archivos seriales originales. Para ampliar el análisis a muestras descartadas hay que conservar también las capturas originales.

Abrir un resultado guardado no inicia corridas ni cambia parámetros de la ESP32. La primera versión completa cubre la lectura, ajuste, ronda de adquisición, comprobación reservada y guardado. La validación del montaje actual sigue pendiente de ensayos físicos.


## Controles del antibloqueo

Se necesita cargar una vez el firmware que incluye el paso 5. Después se pueden cambiar los ajustes desde la aplicación de escritorio, sin recompilar para cada prueba.

1. Conectar la ESP32 y abrir el grupo **Antibloqueo**. Esperar a que aparezca el modo confirmado por la placa.
2. Elegir **Desactivado**, **Solo observar** o **Actuar**. Desactivado conserva el PID habitual. Solo observar registra detecciones. Actuar permite un afloje parcial por ensayo si la caída brusca persiste.
3. Pulsar **Mostrar ajustes** para revisar observación, tolerancia temporal, confirmación, hueco máximo, exceso de caída, velocidad previa mínima, liberación y aumento al regresar. Los tiempos están en milisegundos y las velocidades en RPM. El aumento usa acción normalizada por segundo.
4. Pulsar **Enviar configuración** y esperar la confirmación completa. Se aplica el conjunto de valores, no una mezcla parcial. Si falta respuesta, se rechaza la configuración o la placa se reinicia, la aplicación no considera confirmado el envío.
5. Iniciar el ensayo con la configuración confirmada. No se pueden cambiar los valores durante preparación, frenado o una ronda automática. **Consultar ESP32** vuelve a leer los valores vigentes.

Los valores de prueba son hasta 2° de afloje, 100 ms de duración y un aumento de una unidad de frenado por segundo al regresar. La integral queda congelada hasta devolver el mando. Que la aplicación permita seleccionarlos no constituye validación física. Se conserva el modo Solo observar al arrancar la placa. Los cambios viven en RAM y se pierden al reiniciar la ESP32. Conectar o consultar no activa por sí solo el modo Actuar.

Durante el ensayo se muestran la fase, las detecciones y las liberaciones por separado. Una detección en Solo observar no suma una liberación. La captura serial y los CSV existentes conservan la configuración y los eventos.

**Revisar captura de antibloqueo** abre una tabla con tiempo, significado, valor y código original. Puede consultar la captura actual o una carpeta guardada. **Actualizar lectura** vuelve a leer los archivos, sin enviar órdenes. Los reinicios, archivos y comienzos de ensayo se conservan para no presentar relojes diferentes como un único ensayo. Una captura antigua sin eventos del antibloqueo se identifica como tal, sin asumir que la función estuviera desactivada.

La comparación de periodos conserva los ajustes confirmados en su registro de ronda. Al comparar capturas se avisa si cambian los valores del antibloqueo o si solo una captura los registra. La simulación de planta existente no implementa estos controles y no se presenta como validación del antibloqueo físico.


## Perturbación de prueba

Con la ESP32 conectada y entre ensayos, elige la duración y el extra de frenado en **Perturbación de prueba**. Pulsa **Armar perturbación** y espera que la placa confirme. La barra **Momento en la referencia** selecciona el inicio del pulso desde 0 % hasta 100 %. Empieza en 50 %. La cifra en segundos usa la duración elegida en el panel. La placa calcula el tiempo con la duración del ensayo al iniciar el Ciclo PID. Un pulso cerca del final puede quedar interrumpido u omitirse si el ensayo termina antes. **Desarmar** retira la orden antes de iniciar. Cancelar o un fallo cancela la prueba.

El valor inicial es 200 ms con 25 puntos porcentuales de acción adicional respecto a lo que pedía el PID al comienzo del pulso. El firmware limita la orden al recorrido habitual. Si no hay margen para aumentar el freno, registra que omitió el pulso. La liberación y el retorno del antibloqueo tienen prioridad sobre el pulso.

En **Revisar captura de antibloqueo** aparecen el inicio, el fin o el motivo por el que se omitió o interrumpió el pulso. Puedes comparar ese intervalo con la curva de RPM y la orden al servo. Los valores iniciales son para ajustar con la maqueta.
