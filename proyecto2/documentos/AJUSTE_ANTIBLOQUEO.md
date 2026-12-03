# Ajuste del antibloqueo simplificado

Guía para las pruebas con la maqueta. Actualizada el 2 de diciembre de 2026.

**El detector está habilitado como observador. La liberación temporal ya está programada, pero sigue deshabilitada por defecto.** El paso 4 ya coordina la integral durante el regreso. El paso 5 agrega los controles en la aplicación. Falta la validación con la maqueta.

**Versión de prueba con afloje parcial.** La actuación sigue desactivada al arrancar. En **Actuar**, una detección confirmada puede aflojar el servo hasta 2° respecto a la orden aplicada, con límite de 45° y una duración inicial de 100 ms. La integral conserva el mismo valor durante el afloje y la rampa de regreso. La rampa parte de la orden reducida y aumenta hasta alcanzar lo que pide el PID. La integración normal continúa en el cálculo siguiente.

Antes de aflojar, el firmware compara la caída reciente con la caída de referencia usando lecturas separadas por entre 60 y 100 ms. Aplica el mismo umbral de pendiente que en la ventana larga, escalado por el intervalo real. Con 50 RPM en 200 ms, eso equivale a exigir 15 RPM en 60 ms. Si falta historial, la caída reciente queda por debajo del límite o el PID ya pide aflojar al menos lo mismo, la detección se guarda y aparece **Actuación omitida**.

Esta versión sustituye la liberación completa y el reajuste de la integral descritos más abajo. Esas secciones documentan la versión probada anteriormente. Para comparar en la maqueta, usar el mismo Ciclo PID y el mismo pulso en Solo observar y Actuar.

## Qué queremos detectar

Un frenado que haga caer la velocidad mucho más rápido de lo que pide la referencia. La protección podrá intervenir aunque el disco todavía vaya por encima de la curva. El PID intenta seguirla y la protección limitaría una caída que consideramos excesivamente brusca.

Para detectarlo, comparamos cuánto bajaron las RPM y cuánto debía bajar la referencia durante el mismo intervalo. No basta con estar por debajo de la curva.

Por ejemplo, durante 200 ms la referencia baja de 1000 a 960 RPM y el disco baja de 1000 a 900 RPM. La referencia pedía bajar 40 RPM, pero el disco bajó 100. El exceso de caída es de 60 RPM.

## Valores iniciales para probar

| Ajuste | Valor inicial | Qué controla | Si se aumenta | Si se disminuye |
|---|---|---|---|---|
| Intervalo de observación | 200 ms | Cuánto tiempo hacia atrás se compara la caída del disco con la de la referencia | Para una caída sostenida acumula más diferencia, pero puede tardar más en disponer del historial necesario | Responde sobre un tramo más corto, pero una caída sostenida acumula menos diferencia |
| Exceso de caída | 50 RPM | Cuántas RPM adicionales debe perder el disco respecto de lo pedido por la referencia | Exige una caída mayor y activa menos veces | Detecta caídas menores, con mayor posibilidad de falsas activaciones |
| Tiempo de confirmación | 60 ms | Cuánto debe mantenerse la condición sospechosa con datos nuevos | Filtra eventos breves, pero retrasa la intervención | Interviene antes, pero acepta más eventos aislados |
| Velocidad previa mínima | 400 RPM | Desde qué velocidad previa se permite detectar una caída | Excluye más del tramo de baja velocidad | Permite intervenir más cerca de la parada, donde cuesta más distinguir el comportamiento normal |

**El intervalo y el umbral se ajustan juntos.** Cincuenta RPM de exceso en 200 ms equivalen a una desaceleración adicional media de 250 RPM/s. Si cambiamos el intervalo y mantenemos las mismas 50 RPM, también cambia la sensibilidad. No conviene interpretar el intervalo como un filtro que simplemente se vuelve más conservador al aumentarlo.

El tiempo de confirmación se suma a la observación y al retardo de la medición. No significa que la protección vaya a responder en 60 ms desde que ocurre la perturbación.

## Cuándo se permite evaluar

- El ensayo está en modo PID, con el motor apagado y una orden de frenado aplicada.
- Existe historial suficiente para comparar el intervalo de observación.
- Las lecturas utilizadas son nuevas y confiables, con sus tiempos reales.
- La velocidad al comienzo del intervalo observado supera 400 RPM.

**Las 400 RPM se comprueban antes de la caída, no después.** Una caída de 500 a 200 RPM debe seguir siendo candidata. Al comenzar su confirmación se conserva esa condición previa, para no descartar el evento precisamente porque la velocidad acaba de caer.

Recalcular el PID varias veces con la misma lectura no cuenta como recibir datos nuevos. Una pérdida de señal o una lectura inválida tampoco confirma por sí sola un frenado excesivo. Si se pierde la medición confiable, se interrumpe esa confirmación y se aplica el manejo de medición inválida del sistema.

## Dónde cambiar los valores

El grupo **Antibloqueo** de la aplicación de escritorio permite cambiar todos estos ajustes entre ensayos. Requiere el firmware del paso 5. La placa confirma el conjunto completo antes de que la aplicación lo dé por aplicado. Las constantes de `proyecto2/firmware/freno abs/include/configuracion.h` fijan los valores al arrancar y ya no requieren recompilación para cada ajuste de prueba.

| Constante | Valor inicial | Significado |
|---|---|---|
| `antibloqueoObservadorHabilitado` | `true` | Observa automáticamente los ensayos PID. Con `false` se deshabilita |
| `antibloqueoVentanaUs` | `200000` | Intervalo buscado, en microsegundos |
| `antibloqueoToleranciaUs` | `25000` | Permite usar una lectura anterior de entre 200 y 225 ms |
| `antibloqueoExcesoRpm` | `50.0f` | Exceso mínimo de caída, en RPM |
| `antibloqueoConfirmacionUs` | `60000` | Persistencia mínima del criterio, en microsegundos |
| `antibloqueoMinimaPreviaRpm` | `400.0f` | La velocidad previa debe superar este valor al iniciar un candidato |
| `antibloqueoHuecoMaximoUs` | `100000` | Máxima separación entre lecturas nuevas y máxima edad aceptada de una lectura |

Se elige la lectura más cercana a 200 ms que no acorte ese intervalo. Si no existe una dentro de la tolerancia, no se evalúa la caída y se interrumpe una confirmación pendiente. Un hueco mayor de 100 ms también descarta el candidato y borra el historial. Estos dos márgenes temporales son provisionales.

La tolerancia evita exigir que el sensor entregue una lectura exactamente a los 200 ms. Aumentarla admite intervalos más largos, sobre los que también se calcula la caída de referencia. No conviene ampliarla sin revisar el intervalo real que queda registrado.

## Cómo ir ajustando en la maqueta

1. **Usar el firmware con observador y mantener una configuración conocida del PID.** Registrar ganancias, periodo, referencia, velocidad inicial y estado de la esponja. Comparar con condiciones equivalentes y cambiar un ajuste del detector a la vez.
2. **Correr primero ensayos normales como observador.** Comprobar si el detector señala momentos en los que el frenado era esperable. Si ya activa repetidamente sin una caída anormal reconocible, revisar esas capturas antes de habilitar la liberación.
3. **Introducir una perturbación de frenado identificable en el registro.** Comprobar si señala la caída y cuánto tarda. Una perturbación manual sirve para explorar la reacción, pero no demuestra por sí sola una comparación reproducible entre corridas.
4. **Repetir con los ajustes revisados.** Guardar tanto los ensayos normales como los que contienen perturbación. No elegir los valores solo porque funcionaron en una corrida.
5. **Habilitar la actuación después de revisar el detector.** En esa etapa se comprobarán también la liberación y el regreso al PID.

| Lo que se observa | Qué revisar primero |
|---|---|
| Activa por oscilaciones pequeñas o eventos aislados | Aumentar el exceso exigido o la confirmación y revisar la calidad de la medición |
| No detecta una caída que se ve claramente en los datos | Revisar primero las condiciones de habilitación. Después probar un exceso menor o una confirmación más corta |
| Detecta, pero demasiado tarde | Revisar el retardo del sensor y la confirmación. Si se acorta la observación, revisar también el umbral de exceso |
| Activa al acercarse normalmente a la parada | Revisar el criterio de velocidad previa y los datos de baja velocidad |
| Activa durante una corrección fuerte pero correcta del PID | Revisar si el límite propuesto está restringiendo demasiado el frenado normal |

## Qué conviene guardar para decidir

Por ensayo, conservar la configuración y anotar si hubo perturbación. En cada detección harán falta el momento, la velocidad previa y actual, la caída de la referencia, la caída medida, el exceso y el tiempo confirmado. Conservar también la orden de frenado y la calidad de la medición.

Al probar la actuación, habrá que registrar el inicio de la liberación y el regreso al PID. Eso permitirá separar una detección tardía de una liberación insuficiente.

## Qué buscar en los eventos

La captura existente guarda los eventos `AB_OBS_` en su CSV de eventos. No hace falta otro programa para registrarlos. La marca de tiempo corresponde al momento de evaluación.

| Evento | Qué significa |
|---|---|
| `AB_OBS_MODO` con valor `1` | El ensayo usa observación sin actuación |
| `AB_OBS_CANDIDATO` | Comienza una posible caída anormal. Su valor es el exceso de RPM multiplicado por 100 |
| `AB_OBS_DESCARTE` | El candidato no completó la confirmación. Su valor identifica el motivo |
| `AB_OBS_DETECCION` | Se confirmó el criterio. Su valor es el exceso de RPM multiplicado por 100 |
| `AB_OBS_FIN_EPISODIO` | Terminó el seguimiento de esa detección. No demuestra recuperación física |

Por ejemplo, `AB_OBS_DETECCION` con valor `6500` representa 65 RPM de exceso. Se emite una detección por episodio, en lugar de repetirla en cada vuelta del programa.

En una detección se guardan también los siguientes datos.

- `AB_OBS_PREVIA_X100`, `AB_OBS_ACTUAL_X100`, `AB_OBS_REF_PREVIA_X100` y `AB_OBS_REF_ACTUAL_X100`. Dividir entre 100 para obtener RPM.
- `AB_OBS_INTERVALO_US`, `AB_OBS_CONFIRMADO_US` y `AB_OBS_EDAD_US`. Dividir entre 1000 para obtener milisegundos. La edad indica cuánto tiempo tenía la lectura al evaluarla.
- `AB_OBS_ACCION_PREVIA_X1000`. Dividir entre 1000 para obtener la orden normalizada previa, de 0 a 1.

Los motivos numéricos de descarte o fin de episodio son `1` para condición de caída que deja de cumplirse, `2` para medición inválida o demasiado antigua, `3` para ausencia de frenado, `4` para hueco entre muestras, `5` para tiempo que retrocede y `6` para historial insuficiente o sin espacio. El historial admite 64 lecturas. Al empezar cada ensayo también se registran sus parámetros.

Las pruebas de host verifican la lógica y el guardado de eventos, pero no el retardo real del sensor, del servo o de la transmisión serial. Conviene revisar también la temporización del PID en las capturas físicas.

## Liberación programada en el paso 3

La primera versión ordena liberación completa durante 200 ms. Al terminar, la orden parte de cero y su aumento se limita a una unidad de acción por segundo, hasta alcanzar lo que solicita el PID. Puede reducirse inmediatamente si el PID pide menos. El límite se aplica a la orden normalizada y el servo la convierte a grados enteros, por lo que su movimiento sigue siendo por pasos.

Durante la liberación se pausa el cálculo del PID y se conserva su integral. Al reanudarlo se reinician sus tiempos y el historial derivativo, para no integrar toda la pausa ni producir una derivada por el intervalo suspendido. Al regresar, el paso 4 reajusta la integral en cada cálculo del PID para que su suma con anticipación, P y D corresponda a la orden realmente enviada al servo.

| Constante | Valor provisional | Qué cambiaría |
|---|---|---|
| `antibloqueoActuacionHabilitada` | `false` | Conserva el funcionamiento como observador. Fija el arranque como Solo observar. El modo Actuar se puede seleccionar entre ensayos desde la aplicación |
| `antibloqueoLiberacionUs` | `200000` | Duración mínima de la orden de liberación. Aumentarla mantiene más tiempo el freno suelto |
| `antibloqueoAumentoPorSegundo` | `1.0f` | Máximo aumento de la orden durante el regreso. Reducirlo hace más lento ese regreso |

Se permite una intervención por ensayo. No se rearma automáticamente aunque aparezcan nuevas detecciones. Un ensayo nuevo reinicia esa condición. Cancelaciones, fallos y fin del ensayo conservan prioridad y no dejan una liberación pendiente para el siguiente ensayo.

Si se pierde la medición, no se devuelve el mando usando datos inválidos. El manejo existente de pérdida de señal puede terminar el ensayo. Los 200 ms representan una duración mínima de la orden, no una medición del tiempo físico que tarda el servo en liberar la zapata.

Con actuación habilitada en las pruebas de host, `AB_OBS_MODO` vale `2`. Se agregan `AB_LIBERACION_US`, `AB_AUMENTO_X1000`, `AB_LIBERACION_INICIO`, `AB_RETORNO_INICIO` y `AB_RETORNO_FIN`. El último indica que la orden de regreso alcanzó la petición del PID y que su salida quedó compatible con la orden enviada. No demuestra que se haya recuperado la curva. `AB_I_PAUSA_X1000000` registra la integral conservada al liberar, multiplicada por un millón.

## Coordinación de la integral en el paso 4

Al regresar se calcula la memoria necesaria para la orden enviada.

```text
Integral necesaria = orden enviada − anticipación − proporcional − derivada
```

Por ejemplo, si anticipación y proporcional suman 0,5 y el freno debe permanecer liberado, la integral necesaria es −0,5. Ponerla en cero dejaría una petición de frenado de 0,5.

La corrección se limita al rango de −1 a 1. Después de intervenir se conserva ese rango, incluso si el ensayo no usa anticipación, para no borrar de golpe una compensación negativa al volver al cálculo normal. Un ensayo nuevo recupera el comportamiento inicial. El ajuste externo también puede modificar esta memoria si Ki vale cero, aunque en ese caso el error no la descarga por integración.

El cálculo usa la orden que resulta de convertir a grados enteros para el servo. No mide la posición física ni la fuerza de contacto. El fin del retorno exige que la salida limitada del PID coincida con esa orden dentro de una tolerancia numérica de 0,000001. Esta tolerancia no es un ajuste físico del detector.

Si la integral no puede compensar los demás términos, se conserva el regreso limitado. Una pérdida de medición pausa tanto el PID como el avance temporal de esa rampa. Cancelaciones y fallos siguen teniendo prioridad.

| Evento adicional | Qué representa |
|---|---|
| `AB_SEGUIMIENTO_I` con valor `1` | La actuación usa seguimiento de la integral |
| `AB_I_SEGUIMIENTO_X1000000` | Integral reajustada, multiplicada por un millón |
| `AB_I_LIMITE` | Vale `1` cuando los límites impiden igualar la salida a la orden enviada y `0` cuando sí coinciden |
| `AB_RETORNO_RESIDUO_X1000000` | Salida limitada del PID menos orden enviada, multiplicado por un millón |

Los valores de seguimiento se registran al iniciar y finalizar el retorno y cuando cambia la condición de límite. No se emiten en cada vuelta del programa. Durante el regreso, el diagnóstico del PID usa `AB_RETORNO`. Durante la liberación mantiene `AB_LIBERACION`.

## Ajustes que todavía debemos definir

El detector, la liberación y el regreso tienen valores iniciales para probar. Falta definir un posible rearme dentro del mismo ensayo si las pruebas muestran que se necesita. Los valores físicos y la utilidad de la protección siguen pendientes de validar.


## Controles del antibloqueo

Se necesita cargar una vez el firmware que incluye el paso 5. Después se pueden cambiar los ajustes desde la aplicación de escritorio, sin recompilar para cada prueba.

1. Conectar la ESP32 y abrir el grupo **Antibloqueo**. Esperar a que aparezca el modo confirmado por la placa.
2. Elegir **Desactivado**, **Solo observar** o **Actuar**. Desactivado conserva el PID habitual. Solo observar registra detecciones. Actuar permite una liberación por ensayo y coordina el regreso al PID.
3. Pulsar **Mostrar ajustes** para revisar observación, tolerancia temporal, confirmación, hueco máximo, exceso de caída, velocidad previa mínima, liberación y aumento al regresar. Los tiempos están en milisegundos y las velocidades en RPM. El aumento usa acción normalizada por segundo.
4. Pulsar **Enviar configuración** y esperar la confirmación completa. Se aplica el conjunto de valores, no una mezcla parcial. Si falta respuesta, se rechaza la configuración o la placa se reinicia, la aplicación no considera confirmado el envío.
5. Iniciar el ensayo con la configuración confirmada. No se pueden cambiar los valores durante preparación, frenado o una ronda automática. **Consultar ESP32** vuelve a leer los valores vigentes.

Los 200 ms de liberación completa y el aumento de una unidad por segundo permanecen como valores provisionales. Que la aplicación permita seleccionarlos no constituye validación física. Se conserva el modo Solo observar al arrancar la placa. Los cambios viven en RAM y se pierden al reiniciar la ESP32. Conectar o consultar no activa por sí solo el modo Actuar.

Durante el ensayo se muestran la fase, las detecciones y las liberaciones por separado. Una detección en Solo observar no suma una liberación. La captura serial y los CSV existentes conservan la configuración y los eventos.

**Revisar captura de antibloqueo** abre una tabla con tiempo, significado, valor y código original. Puede consultar la captura actual o una carpeta guardada. **Actualizar lectura** vuelve a leer los archivos, sin enviar órdenes. Los reinicios, archivos y comienzos de ensayo se conservan para no presentar relojes diferentes como un único ensayo. Una captura antigua sin eventos del antibloqueo se identifica como tal, sin asumir que la función estuviera desactivada.

La comparación de periodos conserva los ajustes confirmados en su registro de ronda. Al comparar capturas se avisa si cambian los valores del antibloqueo o si solo una captura los registra. La simulación de planta existente no implementa estos controles y no se presenta como validación del antibloqueo físico.
