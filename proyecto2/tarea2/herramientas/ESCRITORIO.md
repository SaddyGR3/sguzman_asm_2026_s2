# Aplicación de escritorio del banco de frenado

La ventana nativa conserva la conexión serial, simulación, gráficas, ciclos automáticos y captura del banco. Usa PySide6 y comparte la clase Banco con el panel anterior. No abre navegador ni servidor HTTP. La ESP32 sigue ejecutando la medición y el control. Para usar el corte actual a 1400 RPM y el inicio a 1300 RPM hay que cargar el firmware actualizado a la placa.

## Abrir con un archivo Python

Desde cualquier carpeta puedes ejecutar este comando en fish.

```fish
python3 '/home/saddygr/Documentos/GitHub/sguzman_asm_2026_s2/proyecto2/tarea2/herramientas/banco_frenado.py'
```

Si estás dentro de herramientas, basta con `python3 banco_frenado.py`. El archivo también tiene permiso de ejecución para usar `./banco_frenado.py`.

El arranque comprueba PySide6 y pyserial. Si el Python elegido no los tiene, utiliza el entorno `.venv` de esta carpeta. Si todavía no existe un entorno preparado, lo crea e instala `requirements-escritorio.txt`. La primera instalación puede necesitar internet y permisos de escritura en herramientas. No instala paquetes globales. No hace falta activar el entorno a mano.

En GNOME, si el esquema local de `xsettings` carece de la clave `antialiasing`, el lanzador aparta el complemento de tema GTK incompatible de Qt durante esta ejecución. Conserva los complementos necesarios para abrir la ventana y no modifica la configuración del sistema.

`python3 banco_frenado.py --comprobar` verifica el entorno sin abrir una ventana. `--sin-instalar` impide preparar paquetes nuevos. La simulación también necesita `g++` para compilar temporalmente el cálculo PID y la conversión angular del firmware.

## Conectar la ESP32

1. Cierra la conexión del panel anterior y el monitor de PlatformIO para liberar el USB.
2. Selecciona ESP32. La búsqueda periódica omite los puertos ttyS del sistema y elige automáticamente un único USB. Si hay varios, debes elegir. El campo sigue permitiendo un puerto manual.
3. Pulsa Conectar ESP32. Buscar puertos no los abre ni inicia el motor. Abrir la conexión puede reiniciar la placa.
4. Pulsa Consultar estado. Las órdenes y respuestas aparecen en Eventos y órdenes.
5. Elige duración y ángulo, por ejemplo seis segundos y 30 grados, y pulsa Iniciar ciclo fijo. Con el firmware actualizado, el motor corta a 1400 RPM y el freno inicia al bajar a 1300 RPM. La referencia lineal o exponencial se escala con las RPM medidas en ese instante.

Los botones Encender motor y Apagar motor están en Control manual y calibración. Se conserva el campo para otros comandos y el diagnóstico GPIO34. El ensayo automático mantiene el rango de 15 a 45 grados y la calibración manual conserva de 0 a 90 grados. Las ganancias físicas permanecen en el firmware, sin cambiarlas desde esta ventana.

## Probar sin maqueta

Selecciona Simulación e Iniciar simulación. También puedes abrir directamente esa fuente con `python3 banco_frenado.py --simulacion`. Esta opción conecta la planta ficticia, pero no inicia el motor de la maqueta.

Se mantienen los controles de RPM objetivo y ganancias de ejemplo, las referencias lineal, exponencial normalizada y coseno, el ciclo libre, el fijo y el PID simulado. Las referencias fisicas disponibles son lineal y exponencial normalizada. Seleccionar una y pulsar Aplicar figura entre ensayos. El coseno queda solo para simulacion. La figura activa se muestra y su selección se bloquea durante el ensayo.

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
