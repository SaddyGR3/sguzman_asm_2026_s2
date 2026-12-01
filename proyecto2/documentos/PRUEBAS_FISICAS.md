# Guía de pruebas físicas del banco de frenado

Guía preparada el 25 de noviembre de 2026 a partir del firmware de la rama `dg/feat/control-frenado-pid`.

**Actualización vigente del disco:** se usa un disco de MDF de seis ventanas y 12 cm de diámetro nominal. La configuración preparada usa seis detecciones por vuelta, corte de motor a **1200 RPM** e inicio del ensayo a **1100 RPM**, después de observar un techo cercano a 1274 RPM. Se conserva un perfil de 1400/1300 RPM para más adelante. El PID lineal ahora calcula su acción base desde la RPM real y la duración; el filtro de pulsos de seis ventanas admite hasta 1800 RPM. Los apartados finales sobre una y dos marcas conservan el historial de ensayos anteriores y sus umbrales anteriores.

Esta guía permite comprobar el montaje por etapas. Tener pruebas de software aprobadas no significa que la maqueta ya haya sido validada. Completa cada etapa antes de avanzar a la siguiente y conserva los registros de los intentos fallidos.

## Índice

1. [Estado actual y alcance](#1-estado-actual-y-alcance)
2. [Preparar la sesión y el registro](#2-preparar-la-sesión-y-el-registro)
3. [Revisar el montaje sin giro](#3-revisar-el-montaje-sin-giro)
4. [Comprobar el servo y sus límites](#4-comprobar-el-servo-y-sus-límites)
5. [Comprobar el sensor y los pulsos](#5-comprobar-el-sensor-y-los-pulsos)
6. [Verificar el mando del motor](#6-verificar-el-mando-del-motor)
7. [Comprobar preparación y cancelación](#7-comprobar-preparación-y-cancelación)
8. [Medir el giro libre](#8-medir-el-giro-libre)
9. [Medir el frenado fijo](#9-medir-el-frenado-fijo)
10. [Comprobar diagnóstico y finalización](#10-comprobar-diagnóstico-y-finalización)
11. [Preparar y probar el PID](#11-preparar-y-probar-el-pid)
12. [Realizar la comparación final](#12-realizar-la-comparación-final)
13. [Ficha para cada corrida](#13-ficha-para-cada-corrida)
14. [Interpretar eventos frecuentes](#14-interpretar-eventos-frecuentes)
15. [Cerrar la sesión](#15-cerrar-la-sesión)

## 1. Estado actual y alcance

La configuración está en `proyecto2/firmware/freno abs/include/configuracion.h` dentro del repositorio.

| Elemento | Configuración actual | Qué implica |
|---|---|---|
| Servo SG90 | GPIO18 | La posición inicial ordenada es 45 grados. |
| Sensor KY-033 | GPIO34 | Se observan ambos bordes y se cuenta una marca completa. |
| Ventanas por vuelta | 6 | Se debe comprobar que el KY-033 produzca seis pulsos aceptados por vuelta. |
| Señal del motor | GPIO25 hacia IN1 | El equipo comunicó IN2 a tierra en el AD70178. |
| Chip del módulo AD70178 | Pendiente de confirmar | La foto muestra +/−, MOTOR-A/B e IN1–IN4, sin ENA; la ficha de la placa compacta coincide con MX1508. Confirmar la marca física del chip. |
| Motor SunFounder Kepler Kit | 3 V nominales; 1–6 V de operación | La ficha indica cerca de 70 mA sin carga y 800 mA bloqueado a 3 V. |
| Fuente del motor | Solo alimenta el driver; indica 3,5 V, 1–1,1 A al ordenar giro y sigue en CV; mide 3,18 V en +/− del módulo girando | La lectura de corriente es consumo total de módulo y carga. Aislar primero el motor y luego la carga mecánica antes de subir tensión. |
| Voltaje del motor | 1,25 V medidos entre sus dos cables girando | La caída de 1,93 V desde la entrada del módulo es grande. No aumentar la tensión hasta aclarar corriente y causa. |
| Control del motor | `controlMotorHabilitado = true` | Hay que confirmar la actuación real del driver antes del ciclo automático. |
| Actuacion PID | `actuacionPIDHabilitada = true` | Ensayo PI con Kp de 0,005, Ki de 0,004 y Kd en cero. |
| Ganancias PID | Kp 0,005, Ki 0,004 y Kd 0 | Ajuste exploratorio pendiente de validar en la maqueta. |
| Rango automático provisional | 25 a 45 grados | Hay que comprobar contacto, liberación y esfuerzo mecánico con el disco nuevo. |
| Periodo PID provisional | 20 ms | Hay que comprobar su cumplimiento en la placa. |
| Registro nominal | Cada 100 ms | Son unas diez publicaciones por segundo, sin garantizar diez mediciones nuevas. |

El firmware permite elegir referencia lineal o exponencial normalizada desde la app entre ensayos. Hay que pulsar Aplicar figura y comprobar la confirmacion de figura activa antes de iniciar. El coseno sigue disponible solo en simulacion. La exponencial fisica esta implementada, pero queda pendiente de validacion en la maqueta.

Los campos de ganancias y velocidad objetivo de la simulación no ajustan el firmware físico. El motor real se enciende o apaga mediante un GPIO y no regula unas RPM objetivo por sí mismo.

Esta guía no modifica configuraciones ni carga programas automáticamente.

## 2. Preparar la sesión y el registro

### Antes de conectar

- [ ] Anotar quién hace la prueba y quién observa el montaje.
- [ ] Registrar la rama y el commit del firmware que realmente se cargará.
- [ ] Anotar cualquier modificación local de configuración que aún no tenga commit.
- [ ] Identificar el corte físico de alimentación del motor y del actuador.
- [ ] Cerrar PlatformIO Serial Monitor y cualquier programa que ocupe el puerto.

Los comandos siguientes se escriben en una terminal fish.

```fish
cd '/home/saddygr/Documentos/GitHub/sguzman_asm_2026_s2'
git status --short --branch
git log -1 --oneline
```

Registrar por separado qué programa está en la ESP32. Que el repositorio tenga una versión reciente no demuestra que esa versión se haya cargado a la placa.

### Alternativa de terminal

Si se prefiere trabajar sin navegador, ejecutar desde la carpeta de herramientas `python3 panel_frenado.py --modo terminal --puerto-serial /dev/ttyUSB0`, sustituyendo el puerto por el real. La terminal muestra métricas y eventos y permite escribir los mismos comandos con Enter. La guía está en `proyecto2/tarea2/herramientas/TERMINAL.md`. Usar una sola interfaz sobre el puerto serial. Las etapas físicas y los criterios de esta guía son los mismos para las dos interfaces.

### Abrir el panel

```fish
cd '/home/saddygr/Documentos/GitHub/sguzman_asm_2026_s2/proyecto2/tarea2/herramientas'
python3 panel_frenado.py
```

Si falta pyserial, preparar un entorno virtual y usarlo para ejecutar la herramienta.

```fish
python3 -m venv /tmp/asm-panel-venv
/tmp/asm-panel-venv/bin/python -m pip install -r requirements.txt
/tmp/asm-panel-venv/bin/python panel_frenado.py
```

1. Seleccionar ESP32 como fuente, no Simulación.
2. Elegir el puerto correcto y conectar a 115200 baudios.
3. Comprobar que aparezca la fuente ESP32 y que lleguen eventos o diagnóstico.
4. Copiar la ruta de captura que muestra la interfaz.

Abrir el puerto puede reiniciar la placa y llevar el servo a la posición inicial. Hacer esta conexión con el motor apagado y el mecanismo preparado para ese movimiento.

La captura comienza al conectar. Para separar archivos por corrida, cancelar, verificar el estado final, desconectar y volver a conectar antes de la siguiente. La reconexión también puede reiniciar la ESP32. Si se mantiene una conexión para varias corridas, usar los eventos de inicio y final para identificar cada una y anotar esa decisión.

Se guardan `datos_1.csv`, `eventos_1.csv`, `diagnostico_1.csv`, `serial.txt` y `metadatos.json` en una carpeta única bajo `proyecto2/tarea2/capturas/panel/reales`. El sufijo 1 se repite dentro de carpetas distintas y no significa sobrescritura.

## 3. Revisar el montaje sin giro

### Qué hacer

1. Mantener desconectada la alimentación del motor mientras se inspecciona el montaje.
2. Verificar sujeción del disco, eje, acople y mecanismo de frenado. Medir y anotar el diámetro real y su unidad.
3. Revisar que no haya cables ni piezas sueltas en la trayectoria del disco.
4. Comprobar las fuentes y conexiones reales del motor, servo, sensor y driver según sus especificaciones y el módulo físico. No deducir la alimentación a partir de diagramas antiguos propuestos.
5. Confirmar las masas comunes necesarias para las señales de control y la compatibilidad de la salida del sensor con la entrada de la ESP32.
6. Verificar que la alimentación del servo no se tome de la salida de 3,3 V de la ESP32.
7. Identificar físicamente GPIO18, GPIO34, GPIO25, IN1, IN2 y los terminales de alimentación del AD70178.

### Qué registrar

Fotografías del montaje, diámetro, número de marcas, tensiones medidas, fuentes utilizadas y conexiones reales. El documento inicial de componentes contiene propuestas y no sustituye esta comprobación.

### Criterio para continuar

El disco está sujeto, el movimiento tiene espacio libre y las conexiones y alimentaciones están identificadas. No energizar para compensar una conexión dudosa por ensayo y error.

## 4. Comprobar el servo y sus límites

Hacer primero esta prueba con el motor apagado y el freno sin carga mecánica. Si el acople obliga al servo, separarlo para verificar el movimiento antes de aplicar presión al disco.

### Qué hacer

1. Conectar la placa y observar la posición inicial ordenada de 45 grados.
2. En Control manual y calibración, enviar `g45`.
3. Mover hacia el contacto en pasos pequeños. Por ejemplo, `g89`, observar, después `g88` y continuar únicamente mientras el recorrido sea seguro.
4. Identificar el primer contacto y enviar `c` para dejar una marca en los eventos.
5. Identificar un contacto útil sin forzar el mecanismo y enviar `f`.
6. Volver a `g45` y comprobar que el freno realmente se libera.

No saltar directamente a 15 grados solo porque figure como extremo provisional. El recorrido manual admite 0 a 90 grados y no protege automáticamente los límites físicos del montaje.

### Qué registrar

Ángulo que libera, ángulo de primer contacto, ángulo de contacto útil, comportamiento del mecanismo y cualquier vibración o reinicio de la ESP32.

### Criterio para continuar

Las órdenes tienen el sentido esperado y la liberación es real. Si el rango útil cambia, actualizar y documentar la configuración antes de usar ensayos automáticos. La conversión actual supone que 45 grados libera y que bajar el ángulo aumenta el frenado.

## 5. Comprobar el sensor y los pulsos

### Prueba manual de marcas por vuelta

1. Mantener el motor sin alimentación y el freno liberado.
2. Enviar `r` para reiniciar la medición. Este comando no apaga un motor ni libera un servo y solo se usa con el montaje ya en esa condición.
3. Enviar `v` y anotar los contadores iniciales.
4. Girar manualmente diez vueltas completas y terminar en la misma posición angular.
5. Enviar `v` y restar el contador inicial al final.
6. Repetir la comprobación.

Con el disco nuevo se esperan sesenta pulsos adicionales en diez vueltas, siempre que el sensor vea una sola detección completa por ventana. Las capturas anteriores con dos marcas esperaban veinte. Si el resultado no corresponde, revisar ventanas, alineación, nivel activo del sensor, vibración y conexión antes de aceptar las RPM. No cambiar `marcasPorVuelta` para ocultar pulsos falsos.

A velocidad manual muy baja, la medición puede aparecer antigua o sin señal. Para esta primera comprobación se usan los contadores, no la validez continua de las RPM.

### Prueba durante giro

Después de validar el mando del motor en la etapa siguiente, observar una condición de giro estable y comparar RPM cruda, RPM validada, rechazos y pérdidas de cola.

Una publicación cada 100 ms puede repetir una medición anterior. El sensor solo entrega una velocidad nueva cuando llega otro intervalo útil entre marcas.

### Criterio para continuar

Se conoce el número real de pulsos por vuelta y hay una zona de RPM con mediciones recientes y consistentes. Los picos grandes deben investigarse con los registros, no borrarse sin explicación. Si se dispone de tacómetro independiente, usarlo para contrastar las RPM y anotar su incertidumbre.

## 6. Verificar el mando del motor

Esta etapa requiere verificar el driver antes de conectarle el motor y conservar deshabilitada la actuación PID.

### Primera comprobación con motor desconectado

1. Confirmar la conexión comunicada, GPIO25 hacia IN1 e IN2 a tierra.
2. Verificar con instrumentos los niveles y el estado de las salidas según el módulo real, sin conectar todavía la carga mecánica.
3. Una vez comprobada la compatibilidad, cambiar únicamente `controlMotorHabilitado` a `true` en la configuración de la versión de prueba. Mantener `actuacionPIDHabilitada` en `false`.
4. Compilar y cargar esa versión identificada con el motor desconectado. Esta guía no realiza la carga por sí sola.
5. Comprobar que `motor_off` ordene apagado y `motor_on` ordene encendido. La polaridad inicial configurada usa HIGH para encendido y necesita verificación física.
6. Probar arranque y reinicio de la ESP32 sin la carga conectada. El driver no debe encender inesperadamente el motor cuando se conecte después. Revisar el circuito si su entrada queda flotante durante arranque o desconexión.

### Comprobación con giro

Con el montaje listo y el freno liberado, conectar el motor con la alimentación apagada. Encender brevemente mediante `motor_on`, observar y enviar `motor_off`.

Comprobar si el apagado deja girar por inercia o introduce frenado eléctrico. No asumir que equivale a desconectar físicamente los cables del motor. Esa condición deberá mantenerse igual en las comparaciones.

### Criterio para continuar

El encendido y apagado reales corresponden a las órdenes. El evento `MOTOR_CMD` registra una orden y no demuestra por sí solo que la alimentación haya cambiado.

Con `controlMotorHabilitado = false`, `motor_off` tampoco puede actuar sobre GPIO25. Si el motor tiene alimentación externa independiente, hace falta cortar esa alimentación físicamente.

## 7. Comprobar preparación y cancelación

Mantener la actuación PID deshabilitada.

### Qué hacer

1. Con el motor apagado, enviar `tiempo6000`. Es un ejemplo de seis segundos, no una duración final ya validada.
2. Enviar `preparar` o usar Preparar en el panel.
3. Comprobar que el servo se libera, el motor se enciende y el modo cambia a `PREPARACION`.
4. Observar la velocidad y la calidad de medición. La preparación no regula unas RPM elegidas.
5. Antes de iniciar otro modo, enviar `cancelar`.
6. Comprobar apagado del motor, liberación del freno, evento `ENSAYO_CANCELADO` y estado `CANCELADO`.

La preparación tiene un límite de 60 segundos. Durante sus primeros tres segundos se concede un margen para obtener pulsos. Después, una medición inválida persistente puede terminarla con fallo.

Si la orden no llega o los actuadores no responden, usar el corte físico previsto. El botón Cancelar no sustituye ese corte.

### Criterio para continuar

La cancelación funciona físicamente y queda registrada. No iniciar ensayos automáticos si solo se ha comprobado el mensaje en pantalla.

## 8. Medir el giro libre

El giro libre deja el freno liberado. Los efectos del motor y driver al apagarlo forman parte de la condición que se está midiendo.

### Qué hacer

1. Elegir una duración de observación. Para observar una desaceleración lenta puede usarse `tiempo30000`, que son treinta segundos, antes de preparar.
2. Elegir la duración en el panel.
3. Pulsar Ciclo libre · sin freno mecánico o enviar `auto_fijo45`. El motor se apaga a 1200 RPM y el ensayo empieza al bajar a 1100 RPM. Identificar el chip del driver antes de interpretar el estado eléctrico de sus salidas al apagar.
4. Comprobar `MOTOR_CMD` con valor cero, ángulo de 45 grados y modo `FIJO`.
5. Observar y guardar la caída de velocidad. La línea azul y los cálculos PID son solo comparación y no mueven el freno.
6. Conservar la captura hasta cubrir el tramo de velocidad que interesa estudiar.

Al terminar la duración configurada, el modo pasa a `FINALIZADO` y aparece `ENSAYO_FIN_DURACION`. Eso no demuestra una parada. El motor sigue apagado, el servo liberado y la captura continúa.

Si aparece un fallo antes de ese momento, conservarlo y explicar su causa observada. La ausencia de pulsos al detenerse también puede activar el fallo de medición y no debe convertirse en un éxito inventado.

### Qué aprender

Cuánto desacelera el sistema sin contacto de freno, qué velocidades se pueden medir y qué referencias serían demasiado lentas para seguirlas sin volver a encender el motor.

## 9. Medir el frenado fijo

### Qué hacer

1. Elegir un ángulo ya comprobado físicamente. Empezar con contacto leve antes de probar el extremo de mayor frenado.
2. Configurar la duración antes de preparar.
3. Elegir el ángulo en el panel.
4. Pulsar Iniciar ciclo fijo. El comando es `auto_fijoN`, sustituyendo N por ese ángulo. Inicia toda la secuencia y aplica el freno al bajar a 1100 RPM después del corte a 1200 RPM.
5. Comprobar `ENSAYO_FIJO_INICIO`, apagado del motor y una orden angular constante durante el ensayo.
6. Anotar vibraciones, desplazamiento del contacto, ruido del sensor y cambios visibles en la mecánica.
7. Comprobar liberación al terminar o cancelar.

La orden directa al servo es un cambio de consigna, pero el mecanismo tarda en moverse. El instante de orden no garantiza contacto instantáneo ni torque conocido. La rampa del comando `0` no sirve como un escalón de identificación.

### Qué aprender

Cómo cambia la respuesta con distintos ángulos, si el frenado es repetible y si un modelo local representa los datos bajo esas condiciones. Reservar mediciones distintas para validar el modelo, en vez de evaluar solo los datos usados para ajustarlo.

El registro `u_aplicada` pertenece a órdenes del modo PID y queda NaN en FIJO. En este ensayo la entrada conocida es el ángulo ordenado. Conservarlo y no inventar una medición de fuerza o torque a partir de ese campo.

## 10. Comprobar diagnóstico y finalización

### Qué observar durante las pruebas anteriores

| Señal | Qué revisar |
|---|---|
| RPM cruda y validada | Picos, huecos y diferencias entre ambas. |
| Estado de medición | Cuándo es reciente, antigua, sospechosa o sin señal. |
| Rechazos y último periodo rechazado | Si coinciden con vibraciones o interferencias observadas. |
| Pérdidas de cola | Si aumentan durante la prueba. |
| Antigüedad | Si la velocidad mostrada está basada en una marca demasiado vieja. |
| Eventos y modo | Si una orden fue aceptada o solo enviada. |

No desconectar cables de potencia ni mover el sensor junto al disco en giro para provocar un fallo. Si se quiere comprobar pérdida de señal, preparar una forma de bloquear ópticamente la detección desde fuera de las partes móviles y verificarla primero con el sistema detenido.

Una lectura inválida durante 1500 ms continuos en un ensayo puede producir `FALLO_MEDICION`, apagar el motor y liberar el freno. El intervalo se cuenta desde que la lectura se vuelve inválida, no necesariamente desde el último pulso. El apagado y la liberación también deben comprobarse físicamente.

La indicación histórica de cero después de más de un segundo sin pulsos no localiza el instante exacto de parada. Distinguir ausencia de señal de una detención observada por otro medio.

## 11. Preparar y probar el PID

No avanzar a esta etapa únicamente porque la simulación se vea bien.

### Requisitos previos

- [ ] Servo y rango de contacto comprobados.
- [ ] Mando y apagado del motor verificados.
- [ ] Pulsos por vuelta comprobados y medición utilizable.
- [ ] Cancelación física comprobada.
- [ ] Datos de giro libre y frenado fijo guardados.
- [ ] Modelo y condiciones de validez documentados.
- [ ] Referencia y duración compatibles con la capacidad del freno.
- [ ] Ganancias iniciales justificadas para la planta real.

Las ganancias se eligen mediante el modelo, análisis y ajuste experimental. El firmware actual no las sintoniza automáticamente. Los valores usados anteriormente solo en la planta ficticia no validan ganancias para la maqueta. El ajuste inicial actual se justifica por separado con la simulacion por pulsos y se documenta al final de esta guia.

### Preparar la configuración de prueba

Configurar `pidKp`, `pidKi` y `pidKd`, el filtro y el periodo según el diseño. Habilitar `actuacionPIDHabilitada` solo después de las comprobaciones anteriores. El motor también debe estar habilitado. Compilar y cargar la versión identificada y registrar exactamente los valores utilizados.

La primera comprobación de órdenes del PID puede hacerse con el mecanismo de freno desacoplado y el disco sujeto. Sin contacto, el controlador puede pedir frenado máximo al no conseguir desacelerar. Esa prueba verifica órdenes y límites, no demuestra seguimiento.

### Primera prueba con contacto

1. Configurar duración antes de preparar y verificar los valores cargados.
2. Preparar el disco y registrar una velocidad inicial dentro de la condición elegida.
3. Pulsar Iniciar PID.
4. Comprobar `ENSAYO_PID_INICIO`, motor apagado, modo `PID` y estado `CONTROLANDO` cuando la medición sea válida.
5. Observar referencia y velocidad, error, orden angular y acción limitada.
6. Si la velocidad válida queda por debajo de la referencia, comprobar que se ordene liberar el freno.
7. Cancelar ante un movimiento mecánico inadecuado, pérdida de fijación o comportamiento que requiera revisar el montaje. Si falla la comunicación, usar el corte físico.
8. Comparar el registro antes de cambiar un parámetro. Mantener iguales las demás condiciones.

### Final de PID y temporización

El criterio provisional exige completar la referencia y confirmar 100 RPM o menos, con medición válida, durante 300 ms. Hay un máximo de dos segundos adicionales para lograrlo. Si no se confirma aparece `PID_FIN_NO_CONFIRMADO`.

Esto indica baja velocidad estimada y no parada exacta. El sensor puede quedarse sin pulsos al parar y no confirmar el criterio. Es una limitación que se debe estudiar con las pruebas físicas, sin modificar umbrales solo para ocultar fallos.

Revisar `pid_dt_us`, `pid_omitidos` y `pid_tiempo_calculo_us`. El periodo nominal es 20 ms y un intervalo superior a 100 ms entre cálculos termina el modo PID con fallo. La duración del cálculo no incluye toda la latencia del servo o de impresión serial. Registrar resultados reales antes de afirmar que el muestreo es adecuado.

## 12. Realizar la comparación final

El enunciado pide comparar frenado fijo y frenado con PID, con dos velocidades iniciales y al menos tres repeticiones por condición. Para una referencia temporal definida, la matriz mínima es la siguiente.

| Condición | Repetición 1 | Repetición 2 | Repetición 3 |
|---|---|---|---|
| Frenado fijo desde velocidad A | A-F1 | A-F2 | A-F3 |
| PID desde velocidad A | A-P1 | A-P2 | A-P3 |
| Frenado fijo desde velocidad B | B-F1 | B-F2 | B-F3 |
| PID desde velocidad B | B-P1 | B-P2 | B-P3 |

Son doce corridas. Las pruebas de puesta en marcha, el giro libre y los intentos descartados no sustituyen automáticamente estas repeticiones. No se requiere una corrida distinta por cada señal registrada.

### Definir antes de medir

Elegir velocidades A y B dentro del rango validado, una tolerancia para aceptar la velocidad inicial, ángulo fijo de comparación, referencia, duración, ganancias y criterios de fallo. La tolerancia debe quedar documentada y mantenerse entre repeticiones.

El motor actual no tiene regulación de velocidad por PWM. Para obtener dos velocidades iniciales hay que acordar un procedimiento reproducible compatible con el montaje, por ejemplo dos ajustes permitidos de alimentación. Verificar su compatibilidad antes de usarlos. Iniciar mientras acelera también cambia la condición inicial y no se debe presentar como un régimen estable sin comprobarlo.

No usar `motor_off` durante preparación esperando iniciar después el PID, porque ese comando cancela el ensayo activo. El inicio de FIJO o PID ya ordena apagar el motor.

Mantener acople, geometría de contacto, condición del driver al apagar, alimentación, calentamiento y procedimiento tan equivalentes como sea posible. Documentar los cambios y los descartes. Para FIJO conservar el mismo ángulo entre repeticiones. Para PID conservar curva, duración, ganancias y filtro.

Las tres curvas elegidas para el futuro no implican que las doce corridas cubran automáticamente una comparación completa de cada curva. El mínimo indicado corresponde a una comparación con una referencia definida. Si se amplía la evaluación, documentar la matriz adicional.

### Qué comparar

Registrar referencia, velocidad medida, error y acción de control en cada corrida. Usar ángulo y eventos en FIJO, y distinguir acción solicitada, limitada y orden al servo en PID. No confundir orden normalizada con torque medido.

Comparar error de seguimiento mediante una métrica definida, tiempo de frenado bajo un criterio explícito, oscilaciones, saturación y variación entre repeticiones. Elegir la misma ventana de análisis y explicar qué se hace con mediciones inválidas. No convertir huecos o NaN en cero para mejorar la métrica.

El eje de la interfaz usa tiempo de recepción en la PC. Para cálculos usar los tiempos registrados, el tiempo de ensayo y sus eventos de inicio. Un menor tiempo de frenado no demuestra por sí solo mejor seguimiento.

## 13. Ficha para cada corrida

Copiar esta ficha a un archivo junto a los CSV de la corrida.

| Dato | Valor |
|---|---|
| Identificador de corrida | |
| Fecha, hora y participantes | |
| Objetivo de la prueba | |
| Rama, commit y cambios locales | |
| Firmware realmente cargado | |
| Ruta completa de captura | |
| Motor y fuente utilizados | |
| Alimentación medida y ajuste de fuente | |
| Driver y comportamiento de apagado | |
| Diámetro del disco y acople | |
| Marcas por vuelta verificadas | |
| Ángulos de liberación, contacto y ensayo | |
| Modo utilizado | |
| Velocidad inicial objetivo y tolerancia | |
| Velocidad inicial registrada | |
| Referencia y duración configurada | |
| Kp, Ki, Kd y filtro | |
| Periodo de control | |
| Inicio y final identificados por eventos | |
| Motivo de finalización | |
| Observación física del final | |
| Picos, rechazos o pérdidas observadas | |
| Resultado aceptado, descartado o pendiente | |
| Motivo de descarte si corresponde | |
| Cambios para la siguiente prueba | |

`RPM_INICIAL_X100` registra la velocidad inicial multiplicada por cien. Dividir su valor entre cien para recuperar RPM. El valor del panel después de finalizar puede corresponder a una lectura posterior y no a la velocidad exacta de finalización.

## 14. Interpretar eventos frecuentes

| Evento o estado | Interpretación y siguiente comprobación |
|---|---|
| `MOTOR_NO_HABILITADO` | La configuración no permite actuar sobre el GPIO del motor. Revisar la versión cargada y completar la verificación del driver. |
| `REQUIERE_PREPARAR` | No se inició la preparación requerida para comenzar FIJO o PID. |
| `MEDICION_INICIO_INVALIDA` | No hay medición inicial utilizable. Se requieren RPM positivas y válidas, antigüedad de hasta 250 ms y al menos dos pulsos aceptados desde preparar. |
| `PID_ACTUACION_DESHABILITADA` | La versión cargada no permite que el PID mueva el servo. |
| `PID_GANANCIAS_NO_CONFIGURADAS` | No hay configuración PID utilizable con alguna ganancia positiva. |
| `COMANDO_BLOQUEADO_ENSAYO` | La orden interfiere con un ensayo activo. Cancelar antes de cambiar condiciones. |
| `FALLO_TIEMPO_PREPARACION` | Se superó el límite de preparación de sesenta segundos. |
| `FALLO_MEDICION` | La medición inválida persistió. Investigar sensor y estado físico sin asumir avería ni parada. |
| `PID_FALLO_TIEMPO` | El cálculo no se ejecutó dentro del intervalo máximo permitido. Revisar también `PID_RETRASO_US`. |
| `ENSAYO_FIN_DURACION` | Terminó el intervalo de FIJO. No certifica detención. |
| `ENSAYO_PID_FIN_BAJA_RPM` | Se confirmó el criterio provisional de baja velocidad. No certifica parada exacta. |
| `PID_FIN_NO_CONFIRMADO` | Se agotó el tiempo adicional sin confirmar el final de PID. |
| `ENSAYO_CANCELADO` | Se solicitó apagado del motor y liberación del freno. Comprobar la respuesta física. |

## 15. Cerrar la sesión

1. Enviar Cancelar y observar su evento y el estado `CANCELADO`.
2. Verificar físicamente que el motor no recibe la orden de giro y el freno se libera, siempre que esa condición sea segura para el montaje.
3. Esperar a que el disco se detenga antes de tocarlo o ajustar piezas. Si necesita corte físico de energía, usarlo.
4. Desconectar el panel para cerrar los archivos.
5. Completar la ficha y revisar que los CSV y metadatos existan.
6. Conservar fallos y observaciones junto a la captura.

Cerrar el navegador, pausar la vista o desconectar el USB no garantiza cancelar una prueba. El comando `s` solo detiene una rampa manual y no es una parada general del sistema.

## Documentos de apoyo

El enunciado original está en `proyecto2/documentos/Proyectos_ASM_Proyecto_Grupal2_v7.pdf`. La guía del panel está en `proyecto2/tarea2/herramientas/panel/README.md`. La bitácora está en `proyecto2/firmware/freno abs/BITACORA.md`. El archivo `plan.md` con acuerdos se conserva en la carpeta externa de documentos del proyecto.

### Calibración provisional vigente

El rango automatico actual es de 45 grados liberado a 25 grados de frenado fuerte. El disco queda libre a 40 grados y se eligen 45 para dejar margen. Las observaciones y caracterizaciones se conservan en la bitacora. La zona de contacto puede variar entre ensayos. El ensayo fijo inicia con un valor sugerido de 30 grados. No se interpreta esta relación como torque medido. La calibración manual sigue permitiendo órdenes de 0 a 90 grados. Hay que validar el rango en funcionamiento antes de ajustar el PID.

## Secuencia automática por velocidad

El panel permite iniciar un ciclo completo sin cronometrar clics. Desde reposo, elige la duración y el ángulo y pulsa Iniciar ciclo fijo. El botón envía primero la duración y después `auto_fijoN`. Se puede pulsar Ciclo libre para usar `auto_fijo45`, que conserva el freno liberado.

El firmware prepara con servo a 45 grados y motor encendido. Al recibir una velocidad válida y reciente igual o superior a 1400 RPM, apaga el motor y entra en DESCENSO_LIBRE. Mantiene el freno liberado. La primera medición nueva válida igual o inferior a 1300 RPM inicia el ensayo y la referencia. El valor inicial de la referencia es la RPM realmente medida, que puede quedar ligeramente por debajo del umbral por el muestreo. No se interpola un instante exacto de cruce.

`auto_preparar` permite preparar antes de elegir el tipo de ensayo. En ese caso se debe armar con `auto_fijoN` o `auto_pid` durante la aceleración o mientras el descenso todavía supera 1300 RPM. Si se cruza sin una prueba armada, termina con AUTO_SIN_ENSAYO_ARMADO y no inicia un ensayo tardío. Una prueba ya armada no cambia de ángulo por una segunda orden.

Los comandos anteriores `preparar`, `fijoN` y `pid` siguen disponibles para ensayos manuales. Un ensayo automático no admite iniciar por esos comandos manuales. `motor_on` y `motor_off` conservan el control manual fuera de ensayos.

La preparación tiene un máximo de 60 segundos y el descenso libre uno de 15 segundos. Las mediciones inválidas no activan los umbrales. La pérdida persistente de medición, la cancelación y los tiempos máximos apagan el motor, liberan el freno y eliminan la prueba pendiente. El PID fisico queda habilitado desde el 28 de noviembre para el primer ensayo proporcional documentado al final de esta guia. `auto_pid` respeta ese bloqueo antes de encender el motor.

Los eventos AUTO_CORTE_OBJETIVO_RPM y AUTO_INICIO_OBJETIVO_RPM guardan los umbrales. AUTO_FIJO_ARMADO guarda el ángulo. MOTOR_CMD y AUTO_MOTOR_OFF_RPM_X100 identifican el corte y su velocidad. AUTO_INICIO_RPM_X100 y ENSAYO_FIJO_INICIO identifican el inicio del freno. RPM_INICIAL_X100 y REFERENCIA_LINEAL_MS permiten reconstruir la referencia. Los campos X100 están expresados en RPM multiplicadas por cien. Los formatos de los CSV existentes se conservan.

Los umbrales y tiempos están en configuracion.h. La simulación lee esos valores del código compilado y reproduce el ciclo con su planta ficticia. Esto no valida la respuesta física. Para completar el ciclo simulado, su objetivo de aceleración debe ser superior al umbral de apagado.

## Actualizacion del arranque, marcas y final de FIJO

En la etapa histórica de dos marcas se colocaron aproximadamente opuestas. La actualización vigente de seis ventanas está descrita al inicio de esta guía. El filtro de periodo se adapta al limite provisional de 3000 RPM. Comprobar seis conteos por vuelta, niveles estables y RPM coherentes en todo el rango. El limite de un segundo sin pulsos se conserva y no permite medir giros arbitrariamente lentos.

Para comprobar el arranque, detener el disco sobre la zona negra, esperar unos segundos y volver a girar. Debe reanclar sin calcular velocidad usando el tiempo detenido. Repetir con parada sobre zona libre. Confirmar ausencia de la lectura anomala cercana a cero seguida de un salto al arrancar. Al girar despacio pueden existir UNA_MARCA y SIN_SENAL sin RPM validas.

En FIJO, si se observaron al menos tres muestras nuevas, la ultima no supera 400 RPM ni la mitad de la velocidad inicial y despues desaparecen las marcas, aparece FIJO_POSIBLE_PARADA_SIN_PULSOS. El programa conserva el angulo hasta completar la duracion y termina con ENSAYO_FIN_DURACION_SIN_SENAL. Confirmar visualmente si el disco estaba detenido y anotarlo. El evento solo describe evidencia compatible con una parada y tambien podria corresponder a una perdida del sensor. El cero en pantalla sigue siendo estimado y las RPM invalidas siguen siendo NaN en diagnostico.

Comprobar que al finalizar libera a 45 grados. Si reaparece una velocidad valida se registra FIJO_SENAL_RECUPERADA. No se aplica este tratamiento a PID, a datos sospechosos, al desbordamiento de la cola ni a una perdida de señal sin desaceleracion observada. El PID fisico permanece bloqueado hasta diseñar y validar su ajuste.


## Comprobacion del disco con dos marcas

Despues de cargar el firmware, crear una captura nueva para distinguirla de las pruebas anteriores de una marca. Con el motor sin alimentacion, verificar veinte conteos nuevos en diez vueltas completas. A velocidad sostenida, observar si aparecen alternancias repetidas de RPM alta y baja. Una separacion desigual entre marcas puede producir esa alternancia porque el calculo supone media vuelta entre detecciones. No cambiar el numero de marcas para compensar ruido.

Repetir primero una prueba conocida de giro libre y despues un frenado fijo con el mismo angulo de una captura anterior. Dos marcas dan mas oportunidades de actualizar la velocidad durante el frenado. No garantizan una lectura justo antes de la parada ni convierten la ausencia de pulsos en una medida exacta de cero. Se conserva el limite de un segundo sin pulsos, los criterios de validez y el criterio provisional de posible parada.

El filtro de periodo pasa automaticamente de veinte a diez milisegundos, manteniendo el limite exclusivo de 3000 RPM. El periodo equivalente a 1500 RPM pasa de cuarenta a veinte milisegundos. Los registros por serial siguen cada cien milisegundos y no aumentan de frecuencia por este cambio.

Las capturas nuevas deben identificarse como dos marcas por vuelta. Al analizarlas con caracterizar_angulos_freno se debe indicar marcasPorVuelta igual a dos en sus opciones. Los scripts que reconstruyen las capturas historicas conservan una marca y no deben aplicarse sin adaptar a los nuevos periodos. Registrar tambien si la colocacion es aproximada o medida.


## Primer ensayo fisico proporcional del 28 de noviembre

La diferencia pequena entre posiciones de marcas se conserva como limitacion conocida y no bloquea este ensayo exploratorio. Se habilita el PID con Kp de 0,005, Ki y Kd en cero, periodo nominal de 20 ms, dos marcas por vuelta y rango automatico de 45 a 25 grados. Por ahora actua solo la parte proporcional del controlador PID. No sintoniza sus ganancias automaticamente. Los campos K de la aplicacion siguen siendo solo para simulacion.

La seleccion parte de simular_pid_dos_marcas.py. El estudio local representa marcas cada media vuelta y sectores ligeramente desiguales, conservando la fecha real de la ultima medicion entre actualizaciones del controlador. Con Kp de 0,005 los dieciocho escenarios supuestos cubren la banda comun de referencia de 1050 a 550 RPM. El peor MAE de velocidad verdadera simulada es de 103,30 RPM y el maximo salto de orden es de tres grados entre calculos. Ganancias mayores reducen error pero aumentan saltos de orden. Estos criterios justifican un comienzo conservador y no garantizan estabilidad fisica ni seguimiento exacto de toda la curva.

1. Desconectar la fuente serial desde el panel para liberar el puerto y cargar el nuevo firmware con Upload de PlatformIO. Compilar no carga la ESP32.
2. Reiniciar la aplicacion para que tome el rango actualizado y conectar de nuevo la ESP32. Iniciar una captura nueva.
3. Elegir referencia lineal y duracion de seis segundos. Enviar duracion. No modificar varias condiciones a la vez.
4. Pulsar Iniciar ciclo PID desde reposo. No hace falta pulsar Preparar antes. El ciclo enciende el motor, corta al alcanzar unas 1400 RPM y comienza el control al bajar a unas 1300 RPM.
5. Verificar los eventos ENSAYO_PID_INICIO y los nuevos eventos de configuracion. PID_KP_X1000000 debe mostrar 5000, los de Ki y Kd deben mostrar cero y MARCAS_POR_VUELTA debe indicar dos. Los limites registrados son 25 y 45.
6. Observar la orden del servo, la referencia y la velocidad. El error se define como medida menos referencia. Al quedar por debajo se ordena liberar. Se espera un error apreciable porque la ganancia inicial es moderada y no hay integral.
7. Usar Cancelar y liberar freno si se necesita detener el ensayo. Esa orden apaga el motor y libera el contacto. No cerrar la ventana como metodo de cancelacion.
8. Al terminar, desconectar la fuente desde la aplicacion y conservar la carpeta de captura. Revisar los datos antes de cambiar Kp o agregar Ki.

El criterio final del PID conserva la confirmacion de baja velocidad con medicion valida y el tiempo extra existentes. Todavia puede aparecer PID_FIN_NO_CONFIRMADO o FALLO_MEDICION si el disco se detiene sin suficientes pulsos para confirmar baja velocidad. Se conserva ese diagnostico y no se convierte en una parada exacta ni se elimina aumentando umbrales. El registro del tramo de control anterior sigue siendo util para evaluar el primer ajuste. No se ha probado este ajuste fisicamente ni se ha cargado automaticamente.


## Siguiente ensayo con integral pequena

Se prepara Kp de 0,005, Ki de 0,0005 y Kd de cero a peticion del usuario. Sustituye la configuracion proporcional anterior. Mantener referencia lineal de seis segundos, dos marcas y rango de 25 a 45 grados para comparar. Los eventos deben registrar PID_KP_X1000000 con 5000, PID_KI_X1000000 con 500 y PID_KD_X1000000 con cero.

Este Ki es un candidato exploratorio. No se ha validado con el estudio de pulsos ni mediante un ensayo fisico. La aplicacion no cambia las ganancias de la ESP32. Cargar el firmware actualizado antes de probar. Se conservan los criterios de liberacion, cancelacion y fallo de medicion.


## Pendiente de comprobar con seis marcas precisas

Las tres corridas PI con dos marcas muestran seguimiento semejante, pero el tramo final presenta mediciones antiguas, liberaciones temporales y FALLO_MEDICION por ausencia de pulsos. Por decision del usuario se continua el desarrollo con dos marcas y se pospone esta revision hasta disponer de seis marcas uniformemente espaciadas.

Se espera que seis marcas precisas reduzcan el intervalo entre mediciones y el efecto de los sectores desiguales, mejorando la medicion a baja velocidad y reduciendo las interrupciones del control. Es una mejora esperada, pendiente de verificacion fisica. No garantiza confirmar la parada cuando dejan de llegar pulsos ni resolver por si sola todo FALLO_MEDICION.

Al cambiar el disco a seis marcas, configurar marcasPorVuelta en seis y comprobar seis pulsos aceptados por vuelta. Repetir la referencia lineal de seis segundos y revisar antiguedad, liberaciones, error y final registrado antes de dar el pendiente por resuelto. De momento no se cambian el numero de marcas, las ganancias ni los criterios de finalizacion del firmware.


## Siguiente comparacion con Ki de 0,001

Se conserva Kp de 0,005 y Kd cero y se prepara Ki de 0,001. Este ajuste sustituye al Ki de 0,0005 del ensayo anterior. Mantener la referencia lineal de seis segundos, dos marcas y las mismas condiciones de arranque. Cargar el nuevo firmware con Upload y usar Iniciar ciclo PID. Verificar PID_KI_X1000000 con valor 1000. Conservar la captura aun si termina en FALLO_MEDICION.

El candidato se comparo con Ki cero y 0,0005 en dieciocho escenarios locales por ajuste. Reduce el error simulado sin aumentar el salto maximo de orden de tres grados. El modelo solo cubre de 1100 a 500 RPM, con integral inicial cero y parametros de contacto y geometria supuestos. No predice la parada ni garantiza el comportamiento fisico completo. La revision del cierre con seis marcas precisas sigue pendiente y no se cambian sus criterios.


## Prueba directa con Ki de 0,004

Por peticion del usuario se prepara Ki de 0,004, manteniendo Kp de 0,005 y Kd cero. Sustituye el ajuste anterior de 0,001. Conservar referencia lineal de seis segundos, dos marcas y rango de 25 a 45 grados. Tras Upload, el evento PID_KI_X1000000 debe mostrar 4000. Este candidato no se ha validado en la simulacion comparativa ni fisicamente. Observar si la velocidad cae por debajo de la referencia y conservar la captura para comparar. No cambian los criterios de liberacion ni de fallo.


## Comparacion de la descarga gradual de integral

Se mantienen Kp 0,005, Ki 0,004, Kd cero, dos marcas y referencia lineal de seis segundos. Solo cambia la gestion de integral al estar por debajo de la referencia. Antes se borraba de golpe. Ahora el error negativo resta gradualmente Ki por error por intervalo, con integral acotada entre cero y uno. Durante ese tiempo la accion al freno sigue siendo cero. Cancelar, reiniciar o invalidar la medicion siguen borrando la integral.

Cargar el firmware actualizado y repetir dos ciclos PID en las mismas condiciones. Revisar las liberaciones a 45 grados, la evolucion de pid_i y la vuelta al frenado, ademas del error de velocidad. No esperar que desaparezcan todos los saltos, pues se conserva la liberacion inmediata y la medicion con dos marcas. El estudio local previo tiene resultados mixtos y no establece mejora fisica. Conservar tambien las capturas que terminen en fallo.


## Prueba de medicion por vuelta completa

Se suman los dos intervalos entre marcas para calcular RPM validada. Con las dos marcas actuales hacen falta tres detecciones iniciales. Se mantiene una actualizacion por marca y la accion PID usa esta nueva medida. RPM cruda conserva el valor por sector, que puede oscilar por la separacion desigual. Desmarcar Cruda en la grafica para evaluar primero la medida validada, y volver a mostrarla para comparar.

Cargar el firmware mediante Upload y conservar Kp 0,005, Ki 0,004, Kd cero y recta de seis segundos. Observar primero la aceleracion sin PID para comprobar si baja la alternancia que antes aparecia con el servo a 45 grados. Despues ejecutar dos ciclos PID en condiciones iguales y conservar capturas. Los eventos deben indicar MARCAS_POR_VUELTA 2, MEDICION_INTERVALOS 2 y MEDICION_VUELTA_COMPLETA 1.

La medida representa el promedio sobre una vuelta y tiene mas demora durante cambios rapidos que la medida por sector. No agrega pulsos ni garantiza confirmar la parada. Se mantienen los criterios de dato antiguo, falta de señal y cancelacion. La utilidad fisica y el efecto sobre el seguimiento se comprueban con estas pruebas.


## Prueba de accion inicial al entrar en PID

Se mantiene recta de seis segundos, Kp 0,005, Ki 0,004 y Kd cero. Se agrega una precarga inicial de 0,55 de accion, aproximadamente 34 grados. Solo se aplica a PID con esa duracion. Para otras duraciones no se ha ajustado una accion inicial. La precarga es un candidato experimental cerca de 1300 RPM.

Cargar firmware y ejecutar dos ciclos PID desde reposo. El motor corta a 1400 y el freno permanece liberado hasta iniciar el ensayo al bajar a 1300. Comprobar PID_PRECARGA_X1000000 con 550000. Observar especialmente el primer segundo y comparar la separacion inicial respecto a la referencia. La orden empieza cerca de 34 y el PID la ajusta enseguida. Tambien revisar si hay exceso de frenado o liberaciones frecuentes. Conservar las capturas completas. La accion inicial no implica que el servo alcance instantaneamente el angulo pedido.


## Primera prueba fisica con referencia exponencial

La exponencial normalizada usa n_ref(t) = n0 por [exp(-2t/T) menos exp(-2)] dividido entre [1 menos exp(-2)], durante cero a T. Comienza en n0 y llega a cero exactamente en T. Despues conserva cero. Se eligio forma dos para que la cola no pida una desaceleracion menor al rozamiento estimado durante esta prueba de seis segundos cerca de 1300 RPM. El modelo solo se valido en parte del rango, por lo que no es garantia de alcanzabilidad fisica completa.

La forma dos sustituye a la forma tres que usaba antes la exponencial del simulador. Ahora firmware y simulacion coinciden. El coseno no se habilita para la ESP32.

1. Desconectar la captura y hacer Upload del firmware. Reiniciar la app para cargar el selector actualizado.
2. Conectar ESP32, elegir Exponencial normalizada y pulsar Aplicar figura. Esperar que el estado indique figura activa Exponencial normalizada.
3. Establecer duracion de seis segundos. Conservar Kp 0,005, Ki 0,004 y Kd cero.
4. Pulsar Iniciar ciclo PID. Se mantiene el corte de motor a 1400 y el comienzo del ensayo al bajar a 1300 RPM.
5. Verificar REFERENCIA_TIPO con 1, REFERENCIA_FORMA_X1000 con 2000, REFERENCIA_EXPONENCIAL_MS con 6000 y PID_PRECARGA_X1000000 con 700000. La accion inicial es aproximadamente 31 grados, candidata para esta curva y duracion. No se reutilizan los 34 grados de la recta.
6. Conservar dos capturas, incluso si terminan en fallo de medicion. Observar especialmente el inicio, los cruces bajo referencia y el tramo final. El cierre mantiene su pendiente previo y no se modifica en esta prueba.

La referencia inicial pide unas 501 RPM por segundo y al final unas 68. Con el modelo libre actual, el aporte adicional orientativo del freno va de 425 a 29 RPM por segundo. La precarga 0,70 aproxima el inicio usando datos de angulo, sin compensacion continua del modelo. Otras duraciones no usan esta precarga experimental. Para volver a la recta, aplicar Lineal antes de armar el siguiente ensayo. No comparar directamente el MAE de bandas con diferente trayectoria como si fueran la misma condicion.


## Prueba exponencial con accion anticipada continua

El modo nuevo sustituye la precarga exponencial de 0,70 por una base variable que disminuye segun la desaceleracion de la referencia y el modelo local de freno. La integral correctora empieza en cero y puede sumar o restar accion. Kp 0,005, Ki 0,004, Kd cero, medicion por vuelta y forma exponencial dos se conservan. La recta no cambia.

Cargar el firmware y ejecutar dos ciclos con Exponencial normalizada y seis segundos. Aplicar figura y comprobar la confirmacion antes de iniciar. Verificar PID_ANTICIPACION 1, PID_MODELO_ANTICIPACION 1 y PID_PRECARGA_X1000000 0. PID_BASE_INICIAL_X1000000 registra la base calculada, no tiene un valor fijo de 700000. Observar el primer segundo, los cruces bajo referencia y la evolucion de I. Conservar incluso las capturas que terminen en FALLO_MEDICION.

La simulacion local muestra una mejora moderada, pero conserva ciclos de liberacion y grandes saltos de orden. No se afirma que este cambio resuelva todos los quiebres ni la parada. La accion anticipada se limita a la tabla local entre 30 grados y liberado; el PID aun puede corregir dentro del rango fisico de 25 a 45. Si la curva pide menos desaceleracion que el rozamiento o mas de la capacidad real, el modelo no vuelve alcanzable esa trayectoria. El parametro pidAnticipacionExponencial permite volver al modo anterior para comparar.


## Prueba exponencial con reduccion continua al cruzar

Tras cargar esta revision, repetir dos ciclos exponenciales de seis segundos con las mismas ganancias 0,005, 0,004 y cero. La accion anticipada permanece activa. Un error ligeramente negativo ahora reduce el frenado calculado sin ordenar automaticamente 45 grados. Si la suma de base y correccion llega a cero se libera completamente. No se aplica una rampa temporal al servo. La recta conserva su politica anterior.

Comparar las ondulaciones y los saltos de orden con la captura 20261128_102438_177916. Conservar ambas capturas completas. La ausencia de pulsos sigue liberando el freno y puede terminar en FALLO_MEDICION. Este cambio no confirma ni corrige por si solo la parada.
