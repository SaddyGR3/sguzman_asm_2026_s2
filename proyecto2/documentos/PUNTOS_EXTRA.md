# Puntos extra del banco de frenado

Primero se resume qué tenemos y qué falta. Después se explica cómo se podria implementar lo extra.

## Primera parte. Qué hay y qué se necesita

### 1. Cómo funciona nuestro sistema

El motor acelera el disco y se apaga antes del ensayo. A partir de ahí, el servo aplica fricción para intentar seguir una curva de velocidad decreciente.

La curva indica a qué velocidad debería girar el disco en cada momento y qué tan rápido debería bajar esa velocidad. El programa usa las mediciones de ensayos anteriores para estimar cuánto freno hace falta para conseguir esa bajada. Ese cálculo se llama anticipación. Se actualiza durante el ensayo y permite aplicar una base de frenado sin esperar a que aparezca un error.

Después, el PID compara la velocidad medida con la deseada y aumenta o reduce esa base de frenado para corregir la diferencia.

### 2. Qué está implementado

| Parte | Qué hace actualmente |
|---|---|
| Secuencia automática | Acelera, apaga el motor y comienza el ensayo al alcanzar la velocidad de inicio |
| Dos velocidades de inicio | Permite seleccionar donde empieza el ensayo, aproximadamente 1300 o 1100 RPM |
| Medición | Está configurada para seis ventanas y promedia los intervalos de una vuelta. Actualiza la estimación con cada detección aceptada |
| Freno fijo | Mantiene un ángulo elegido durante el ensayo |
| Control PID | Calcula la acción con un periodo nominal de 20 ms. Las ganancias iniciales son Kp 0,005, Ki 0,004 y Kd cero |
| Ajuste de ganancias | Permite cambiarlas desde la aplicación entre ensayos |
| Control por regiones | Selecciona dos juegos de ganancias por RPM validada con histéresis; está apagado por defecto. La conmutación se comprobó físicamente; la mejora frente a ganancias fijas aún no es repetible |
| Curvas de velocidad deseada | Recta, que baja a ritmo constante, y exponencial, que baja más rápido al inicio y más despacio al final. Ambas parten de la velocidad inicial medida y llegan a cero al terminar el tiempo elegido |
| Servo | Usa un rango automático de 32 a 45 grados, donde 45 libera el freno |
| Aplicación | Muestra gráficas, controla ensayos y guarda datos, eventos y diagnóstico |
| Análisis | Hay scripts para evaluar seguimiento, ajustar modelos y comprobar predicciones con otras corridas |

En el código, la exponencial se llama **normalizada** porque se ajustó para comenzar en la velocidad inicial y llegar a cero al terminar el tiempo elegido. Por ejemplo, una referencia de seis segundos desde 1300 RPM empieza en 1300 y termina en cero a los seis segundos. Eso describe la curva deseada, no garantiza que el disco la siga exactamente.

Esto solo describe lo que hay en codigo, en la implementacion real puede variar ligeramente.

El PID conserva temporalmente la última acción ante una lectura inválida. Puede finalizar por parada inferida, que no equivale a medir cero RPM.

### 3. Qué falta comprobar antes de priorizar extras

Hay capturas reales del 2 de diciembre que registran seis ventanas y el PI vigente. También hay corridas PID regionales con transición confirmada. Sus errores cambian entre repeticiones y tramos de velocidad; falta demostrar una mejora regional repetible y comprobar que el modelo y la referencia siguen siendo adecuados para el montaje actual. Ver la [guía de ganancias por regiones](GUIA_GANANCIAS_POR_REGIONES.md) para la configuración y los resultados.

| Pendiente | Qué permitiría darlo por comprobado |
|---|---|
| Medición con el disco actual | Confirmar seis detecciones por vuelta y revisar la calidad de la señal durante el frenado |
| Modelo actualizado | Predecir una corrida nueva sin usarla para reajustar sus parámetros |
| Referencia alcanzable | Comprobar que el disco puede seguirla dentro de los límites actuales |
| Ajuste del controlador | Conservar pruebas del efecto de P, I y D y justificar las ganancias finales. Kd puede quedar en cero |
| Comparación final | Completar las doce corridas comparables de freno fijo y PID |

El enunciado pide **dos modos × dos velocidades iniciales × tres repeticiones**, para una referencia(una curva deseada) definida. Son doce corridas con condiciones que se puedan comparar.

Como primera candidata conviene estudiar la recta de seis segundos. La exponencial desde 1300 RPM pide al inicio más desaceleración de la que representa la tabla actual del modelo. Esto hay que comprobarlo fisicamente.

### 4. Qué pide cada punto extra

La sección 4 del enunciado da hasta quince puntos adicionales en la parte funcional. Solo se habilitan si funciona lo básico y requieren **demostración funcional, datos y análisis**.

| Extra | Qué hay que demostrar | Puntos máximos | Dificultad estimada |
|---|---|---|---|
| Periodos o discretizaciones | Dos configuraciones, diferencias justificadas y comparación física de estabilidad y desempeño | 3 | Baja a media |
| Identificación semiautomática | Adquisición y ajuste automatizados, con predicción validada sobre datos nuevos | 2 | Media |
| Perturbaciones | Una alteración reproducible, segura y medible, y la respuesta del control ante ella | 2 | Media a alta si hay que preparar el mecanismo |
| Control por regiones | Ganancias distintas según velocidad y comparación frente a ganancias fijas | 3 | Media, con bastante ajuste |
| Antibloqueo simplificado | Detectar una caída anormal y aliviar temporalmente el freno, con umbrales justificados y comparación | 5 | Media a alta |

Son dificultades estimadas*

## Segunda parte. Cómo se podría implementar

### 5. Comparar dos periodos del PID

**La idea.** Comparar 20 y 50 ms conservando ganancias, curva y anticipación, para ver cuánto afecta recalcular el freno con distinta frecuencia.

1. Preparar dos configuraciones del firmware y registrar cuál está activa.
2. Revisar el PID calculado paso a paso. La integral ya usa el tiempo transcurrido y la derivada las fechas de mediciones nuevas. Comprobar ambos comportamientos.
3. Repetir la misma prueba con cada periodo y comparar los resultados.

**Cómo comprobarlo.** Comparar error, oscilaciones, cumplimiento del periodo y tiempo en los límites del freno, manteniendo condiciones iniciales equivalentes.

**La dificultad.** El registro de 100 ms necesita eventos o contadores adicionales para observar cambios rápidos. Recalcular más rápido tampoco crea mediciones nuevas.

**Primera versión implementada.** La aplicación permite seleccionar 20 o 50 ms entre ensayos y muestra el valor confirmado por la ESP32. Cada ensayo registra la configuración y un resumen de temporización. Comparar capturas PID permite elegir dos corridas y revisar curvas, errores y cobertura válida. Las pruebas en computadora y la compilación ESP32 pasaron. Queda pendiente comparar físicamente ambos periodos en la maqueta. Si funcionan parecido, se puede presentar esa conclusión con sus datos.

### 6. Integrar la identificación semiautomática

**La idea.** Conectar captura y scripts de ajuste para obtener un modelo con menos trabajo manual.

1. Preparar una herramienta que coordine los ensayos, guarde sus capturas y compruebe que contienen datos válidos.
2. Ejecutar el ajuste con los scripts existentes y exportar los parámetros junto con las condiciones en que sirven.
3. Adquirir una corrida nueva y comparar su velocidad con la predicción, manteniendo fijos los parámetros obtenidos.

**Cómo comprobarlo.** Mostrar adquisición y ajuste coordinados. Comparar predicción y medida con gráficas y errores, usando datos separados para validar.

**Qué puede complicarlo.** Los scripts y protocolos deben corresponder al servo y al disco actuales. Ejecutar un ajuste sobre archivos seleccionados a mano no demuestra por sí solo la integración de adquisición y ajuste.

Es una buena segunda opción. El operador puede preparar la maqueta. El ajuste puede ejecutarse en la computadora.

### 7. Probar rechazo de perturbaciones

**La idea.** Introducir una alteración conocida y comprobar si el PID reduce su efecto sobre el seguimiento. El enunciado exige que sea reproducible, segura y medible.

**Por qué no basta tocar el disco.** Un golpe con el dedo altera el movimiento, pero cambia de fuerza, dirección y duración en cada intento. Una palanca manual con tope tampoco resuelve todo. El tope limita el recorrido, pero la mano todavía puede introducir vibraciones y diferencias en la rapidez de aplicación, la presión y el tiempo de contacto.

Hay dos alternativas que podríamos estudiar.

**Opción A. Aplicar rozamiento adicional durante el ensayo**

Se necesita un contacto independiente del freno principal, montado de forma estable y con presión controlada. Otro servo o actuador podría aplicarlo durante un tiempo programado y siempre en el mismo momento de la referencia. El actuador por sí solo no garantiza repetibilidad. También hay que fijar la geometría del contacto y comprobar su efecto en varias pruebas.

1. Caracterizar el contacto con corridas de freno fijo, midiendo cuánto cambia la desaceleración y cuánto varía entre repeticiones.
2. Registrar su aplicación y retirada mediante eventos sincronizados con la captura.
3. Repetir con PID, conservando curva y ganancias, y comparar con las corridas sin perturbación.

Se mediría cuánto aumenta el error, cómo cambia la orden del freno principal y cuánto tarda el seguimiento en volver a una banda definida antes de probar. La alteración debe ser moderada para dejar margen de compensación. Si detiene el disco, liberar el freno principal no recupera la velocidad perdida.

**Opción B. Cambiar la inercia entre ensayos**

El enunciado también menciona cambios de inercia. Consistiría en comparar el disco original con una configuración de masa adicional bien fijada y equilibrada, instalada con el disco detenido. La inercia representa cuánto se resiste el conjunto a cambiar su velocidad.

Se conservarían controlador, curva y velocidades iniciales para observar cómo cambia el seguimiento. Habría que registrar la masa, su posición y la variación entre repeticiones. Esta prueba estudia el funcionamiento con una planta modificada. No muestra la recuperación después de una perturbación aplicada a mitad del ensayo y debe explicarse con esa diferencia.

**Qué implica para nosotros.** Otro servo no es obligatorio, pero un cambio de rozamiento durante el ensayo necesita un mecanismo cuya repetibilidad se pueda demostrar. Cambiar la inercia también requiere preparación mecánica. Si no existe ya una de estas soluciones, este extra tiene menor prioridad que comparar periodos o integrar la identificación.

### 8. Usar ganancias por regiones de velocidad

**La idea.** Usar ganancias distintas en dos zonas de velocidad, si los datos justifican esa diferencia.

1. Revisar el error por zonas y elegir una separación justificada por los datos.
2. Ajustar las ganancias de cada región y permitir el cambio durante el ensayo, conservando adecuadamente la memoria del PID.
3. Evitar cambios repetidos cerca de la frontera mediante una banda de histéresis. Esto significa usar umbrales de entrada y salida diferentes.

**Cómo comprobarlo.** Comparar ganancias fijas y por regiones con la misma curva. Medir error por zona y saltos de acción durante la transición.

**Primera versión implementada.** El firmware selecciona dos juegos de ganancias según RPM validada, con banda de histéresis y transición que conserva la memoria del PID. Los comandos permiten configurar ambos juegos entre ensayos y elegir modo fijo o regional; los eventos registran la configuración y cada cambio. La guía de configuración y comparación está en [GUIA_GANANCIAS_POR_REGIONES.md](GUIA_GANANCIAS_POR_REGIONES.md). Falta ajustar ganancias con ensayos físicos y demostrar una diferencia repetible frente al modo fijo.

Es posible, pero requiere más ajuste del que sugiere agregar un simple condicional. Las curvas distintas y la anticipación actual no cumplen este extra.

### 9. Agregar antibloqueo simplificado

**La idea.** Detectar una caída anormal de velocidad y reducir temporalmente el frenado.

1. Estimar la desaceleración con mediciones nuevas y sus tiempos. Caracterizar primero las caídas normales para justificar un umbral de detección.
2. Programar detección, alivio temporal y retorno al control. Coordinar la integral del PID para que no contrarreste el alivio ni provoque un salto al volver.
3. Comparar la función activada y desactivada ante una condición reproducible de frenado excesivo dentro de los límites del montaje.

**Cómo comprobarlo.** Registrar caída detectada, alivio y efecto sobre la velocidad. Revisar falsas detecciones durante corridas normales.

**La dificultad.** El ruido puede causar falsos disparos y los retardos pueden producir un alivio tardío. La ausencia de pulsos no demuestra bloqueo.

Es la opción más arriesgada para un plazo corto. Liberar al quedar bajo la referencia no cumple este extra. Tampoco se mide deslizamiento vehicular, porque no tenemos velocidad longitudinal del vehículo.

### 10. Qué guardar para poder demostrar el resultado

Para cada comparación hace falta conservar lo siguiente.

- La configuración real de la placa y el estado del montaje.
- La carpeta completa de cada captura, con datos, eventos, diagnóstico y registro serial.
- Una gráfica que reúna referencia, velocidad y acción del freno.
- Una tabla de errores y variación entre repeticiones, indicando qué tramos tuvieron medición válida.
- Un video breve de la función y una nota sobre lo observado físicamente al terminar.

Conviene usar RMSE, un error global que da más peso a las desviaciones grandes, o IAE, que acumula el error absoluto a lo largo del tiempo. Las comparaciones deben usar ventanas equivalentes y mostrar los huecos de medición.

El porcentaje que muestra actualmente la aplicación solo considera muestras recientes con referencia mayor de 300 RPM. Sirve como resumen parcial, pero no evalúa todo el tramo final. Un cero estimado por ausencia de pulsos tampoco cuenta como cero medido.

### Dónde está el código relevante

Los archivos están en el repositorio `sguzman_asm_2026_s2`. Las rutas siguientes se buscan desde la carpeta principal del repositorio.

**Enunciado**

`proyecto2/documentos/Proyectos_ASM_Proyecto_Grupal2_v7.pdf`

Los experimentos finales están en el punto 6 de Especificación. Los requisitos básicos y los extras están en los apartados Requerimientos mínimos de funcionamiento y Puntos extra opcionales.

**Firmware de la ESP32**

Carpeta `proyecto2/firmware/freno abs/`.

| Archivo dentro de esa carpeta | Para qué revisarlo |
|---|---|
| `include/configuracion.h` | Periodo del PID, ganancias iniciales, número de ventanas y límites del servo |
| `src/pid.cpp` | Cálculo del PID, integral, derivada y límites de la acción |
| `src/control_pid.cpp` | Aplicación del PID al freno y cambio de ganancias |
| `src/ensayos.cpp` | Secuencia de cada ensayo, eventos y finalización |
| `src/medicion.cpp` | Cálculo de RPM y tratamiento de pulsos |
| `src/anticipacion.cpp` | Estimación de frenado a partir del modelo |

**Aplicación y análisis**

Carpeta `proyecto2/tarea2/`.

| Archivo dentro de esa carpeta | Para qué revisarlo |
|---|---|
| `herramientas/panel_frenado.py` | Comunicación con la placa, captura y resumen de resultados |
| `matlab/modelar_giro_libre.m` | Ajuste y validación del modelo sin freno |
| `matlab/caracterizar_angulos_freno.m` | Estimación del efecto de cada ángulo de frenado |

La revisión inicial correspondía al código del 1 de diciembre de 2026, commit `33e6805`. Las primeras versiones de periodos y regiones se añadieron después.

### 11. Orden recomendado de trabajo

| Orden | Qué hacer | Dependencia y esfuerzo | Cuándo darlo por terminado |
|---|---|---|---|
| 1 | Confirmar el montaje y adquirir datos actuales | Acceso a la maqueta. Bajo a medio | Configuración registrada y medición revisada durante el frenado |
| 2 | Cerrar los requisitos básicos | Datos actuales. Medio | Modelo validado, referencia alcanzable, ajuste justificado y doce corridas comparables |
| 3 | Comparar dos periodos | Base funcional. Bajo a medio | Dos configuraciones justificadas y comparación física con datos |
| 4 | Integrar identificación semiautomática | Protocolos y scripts actualizados. Medio | Adquisición y ajuste coordinados, más predicción sobre una corrida nueva |
| 5 | Validar regiones o considerar perturbaciones | Datos físicos comparables o mecanismo repetible. Variable | Comparación que muestre la función y sus límites |
| 6 | Considerar antibloqueo | Medición confiable y escenario defendible. Alto | Detección y alivio comprobados, con revisión de falsos disparos |

Para los extras se recomiendan tres repeticiones por configuración. Es una propuesta para dar solidez a la comparación, no una exigencia textual adicional de la sección 4. Las corridas base pueden reutilizarse si sus condiciones coinciden.

La propuesta es cerrar primero las comparaciones de periodos y regiones y después la identificación semiautomática. Perturbaciones tendría sentido si ya hay un mecanismo preparado y comprobable. El código de un extra puede estar implementado sin que su desempeño físico esté validado.
