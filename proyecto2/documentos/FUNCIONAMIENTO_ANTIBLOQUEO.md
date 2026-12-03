# Cómo funciona el detector y cómo actuaría el antibloqueo simplificado

Guía de estudio del diseño discutido el 2 de diciembre de 2026.

**El firmware conserva el modo observador por defecto. El paso 3 agrega la liberación temporal y un regreso con aumento limitado, todavía deshabilitados.** El paso 4 ya coordina la integral durante el regreso. La actuación sigue deshabilitada al arrancar y se puede elegir entre ensayos desde los controles del paso 5. Todos los valores requieren prueba física.

Para consultar qué ajustar en la maqueta, usar también `AJUSTE_ANTIBLOQUEO.md`. Este documento explica la lógica y sus motivos.

**Versión de prueba con afloje parcial.** La actuación sigue desactivada al arrancar. En **Actuar**, una detección confirmada puede aflojar el servo hasta 2° respecto a la orden aplicada, con límite de 45° y una duración inicial de 100 ms. La integral conserva el mismo valor durante el afloje y la rampa de regreso. La rampa parte de la orden reducida y aumenta hasta alcanzar lo que pide el PID. La integración normal continúa en el cálculo siguiente.

Antes de aflojar, el firmware compara la caída reciente con la caída de referencia usando lecturas separadas por entre 60 y 100 ms. Aplica el mismo umbral de pendiente que en la ventana larga, escalado por el intervalo real. Con 50 RPM en 200 ms, eso equivale a exigir 15 RPM en 60 ms. Si falta historial, la caída reciente queda por debajo del límite o el PID ya pide aflojar al menos lo mismo, la detección se guarda y aparece **Actuación omitida**.

Esta versión sustituye la liberación completa y el reajuste de la integral descritos más abajo. Esas secciones documentan la versión probada anteriormente. Para comparar en la maqueta, usar el mismo Ciclo PID y el mismo pulso en Solo observar y Actuar.

## 1. Qué problema queremos resolver

El PID intenta que la velocidad del disco siga una referencia de frenado. Si el disco gira demasiado rápido respecto de esa curva, aumenta el freno. Si gira demasiado lento, lo reduce.

La protección propuesta vigilaría otra condición. Si la velocidad está cayendo excesivamente rápido respecto de lo pedido, podría liberar temporalmente el freno aunque el PID todavía solicite frenado.

Esto puede ocurrir estando por encima de la referencia. Por ejemplo, el disco puede seguir girando más rápido de lo deseado, pero acercarse a la curva mediante una caída demasiado brusca. El PID busca reducir el error y la protección impondría un límite a esa caída.

**Si solo liberáramos por estar debajo de la referencia, estaríamos repitiendo una función del PID.** La protección necesita un criterio adicional y una mejora que pueda comprobarse en los ensayos.

En esta maqueta solo se mide la velocidad del disco. No se obtiene una medida independiente del deslizamiento de una rueda. Por eso la activación significaría que se detectó una caída anormal según nuestro criterio, no que se haya confirmado un bloqueo de un vehículo.

## 2. Dónde se ejecutaría y quién mandaría sobre el freno

El detector se ejecuta en la misma ESP32, usando el sensor existente. La aplicación ya guarda sus eventos mediante la captura habitual. El paso 5 permite cambiar sus parámetros entre ensayos desde la aplicación de escritorio. En la futura actuación se usará el mismo servo y la decisión no dependerá de que la computadora envíe una orden a tiempo.

El PID y la protección no deberían escribir órdenes contradictorias al servo. Habría una selección de la acción final que respete la prioridad de la protección. Cancelaciones y fallos del ensayo seguirían teniendo prioridad sobre el funcionamiento normal.

```mermaid
flowchart LR
    R[Referencia] --> P[PID y anticipación]
    M[Medición de velocidad] --> P
    R --> D[Detector de caída anormal]
    M --> D
    P --> S[Selección de la orden final]
    D --> S
    S --> F[Servo del freno]
    S -. Coordinación de la integral .-> P
```

El diagrama representa el diseño completo propuesto. Por defecto, el detector solo registra eventos. La selección de una orden alternativa y la coordinación de la integral ya están programadas, pero permanecen deshabilitadas por defecto.

## 3. Qué compara el detector

Se observa un intervalo reciente y se toman sus velocidades inicial y final, junto con los valores de la referencia en esos mismos momentos.

| Símbolo | Significado |
|---|---|
| n₀ | Velocidad medida al comienzo del intervalo |
| n₁ | Velocidad medida al final |
| r₀ | Referencia al comienzo del mismo intervalo |
| r₁ | Referencia al final |

El cálculo implementado es sencillo.

```text
Caída medida = n₀ − n₁
Caída pedida = r₀ − r₁
Exceso de caída = caída medida − caída pedida
```

Con una observación de 200 ms, este sería un ejemplo de activación candidata.

| Valor | Comienzo | Final | Caída |
|---|---|---|---|
| Referencia | 1000 RPM | 960 RPM | 40 RPM |
| Velocidad medida | 1000 RPM | 900 RPM | 100 RPM |

El disco perdió 60 RPM más de lo pedido. Supera el umbral inicial propuesto de 50 RPM y comienza la confirmación.

No es necesario que ambas velocidades coincidan al inicio. Si el disco comenzara en 1100 RPM y terminara en 1000 RPM, mientras la referencia baja de 1000 a 960 RPM, también habría 60 RPM de exceso. El disco seguiría 40 RPM por encima de la referencia al final, pero habría reducido esa diferencia muy rápido.

En términos del error del PID, el exceso también puede escribirse como `error inicial − error final`. Estamos mirando la rapidez con que cambia el error durante el intervalo, no solamente su valor actual.

Este criterio podría señalar una corrección fuerte que fuera aceptable en el ensayo. Ese es uno de los motivos para comenzar como observador y comprobar si los límites aportan una protección útil.

### Valores iniciales para probar

| Parámetro | Propuesta |
|---|---|
| Intervalo de observación | 200 ms |
| Exceso mínimo de caída | 50 RPM |
| Confirmación | 60 ms con mediciones nuevas y confiables |
| Velocidad previa mínima | Superior a 400 RPM |

Las 50 RPM se interpretan sobre el intervalo de observación. Con 200 ms equivalen a una desaceleración adicional media de 250 RPM/s respecto de la referencia. No son una tolerancia de posición respecto de la curva.

## 4. Qué mediciones sirven

El cálculo debe usar lecturas nuevas, confiables y ordenadas por su tiempo real. Ejecutar el PID a 20 o 50 ms no significa que siempre exista una medición nueva en cada cálculo. Reutilizar una lectura no aporta otra confirmación del fenómeno.

La medición actual representa un promedio sobre una vuelta completa del disco y puede actualizarse antes de terminar la siguiente vuelta. Las lecturas consecutivas pueden compartir parte de los intervalos observados. No deben tratarse como pruebas independientes de un mismo evento.

La primera versión mantiene un historial de hasta 64 lecturas. Para cada lectura nueva busca la anterior más cercana a 200 ms, sin acortar el intervalo. Admite una separación de entre 200 y 225 ms. Si no encuentra ese extremo, no calcula una caída y corta una confirmación pendiente.

Cada lectura conserva su tiempo de medición y la referencia correspondiente. Para obtener la referencia se descuenta la edad de la lectura del reloj actual. La referencia usa milisegundos, por lo que esa alineación puede tener un redondeo inferior a 1 ms. Se excluyen las lecturas anteriores al comienzo del ensayo.

Una separación mayor de 100 ms entre lecturas nuevas borra el historial y corta la confirmación. Una lectura de más de 100 ms de edad tampoco es válida para el observador. Esos límites son provisionales. Un desbordamiento normal del contador de microsegundos conserva los intervalos relativos, mientras un retroceso del tiempo reinicia el historial.

Una lectura inválida o una pérdida de señal no demuestra por sí sola una caída física. Tampoco se deben sustituir esos datos por cero para fabricar una desaceleración. Si se pierde la medición confiable, se interrumpe la confirmación del candidato y se aplica el manejo de medición inválida del ensayo.

El firmware actual ya maneja esa pérdida de medición y puede terminar un ensayo por fallo o parada inferida. Esa lógica debe coordinarse con la protección, sin convertir cualquier pérdida del sensor en una liberación por antibloqueo.

## 5. Cuándo empieza y termina una confirmación

El detector evalúa cuando hay un ensayo PID activo, motor apagado, una orden de frenado aplicada e historial suficiente. La velocidad al comienzo del intervalo observado debe superar el límite previo propuesto de 400 RPM.

El límite usa la velocidad anterior a la caída. Si el disco pasa de 500 a 200 RPM, sigue siendo candidato. Al comenzar una confirmación se conserva esa condición previa para no descartar el evento porque la velocidad actual ya cayó por debajo del límite.

La secuencia implementada es esta.

1. Una comparación válida supera o iguala el exceso de 50 RPM y comienza un candidato.
2. Las mediciones nuevas siguientes permiten volver a evaluar la condición.
3. Si continúa cumpliéndose durante al menos 60 ms, se confirma la detección.
4. Si deja de cumplirse o aparece una medición inválida, se descarta esa confirmación. Un candidato posterior empieza su propio tiempo.

El tiempo transcurrido por sí solo no confirma nada si no llegan mediciones nuevas. Tampoco se suman ratos separados en los que el exceso estuvo por encima del umbral.

**Confirmar durante 60 ms no significa que la perturbación haya durado 60 ms.** Un golpe breve puede dejar una caída que permanece visible en el intervalo de observación durante las mediciones siguientes. Confirmamos que el criterio sigue apareciendo en los datos, no que la fuerza externa siga aplicada.

Una detección se registra una sola vez mientras persiste el episodio. Cuando el criterio deja de cumplirse o se pierde una condición necesaria, se registra su fin. Esto permite reconocer otra caída posterior, pero no constituye una comprobación de recuperación física ni el rearme de una actuación.

## 6. Qué ocurre ahora y qué faltaría al intervenir

**Con la configuración actual, confirmar una caída solo genera eventos.** La orden final sigue proviniendo del PID y de su anticipación. El paso 3 agrega una actuación que puede probarse activando su constante de compilación, y el paso 5 permite elegir Actuar desde la aplicación. Al arrancar se mantiene Solo observar.

| Etapa propuesta | Qué ocurre |
|---|---|
| Seguimiento | El PID determina la acción y el detector observa |
| Confirmación | Se verifica el candidato mientras el PID conserva el mando |
| Intervención | La protección determina la orden de frenado |
| Regreso | Se prepara y devuelve el mando al PID evitando un salto de acción |
| Rearme | Se permite una detección posterior cuando se cumplan las condiciones que definamos |

La selección de la acción ya tiene cuatro estados programados. En seguimiento acepta la orden del PID. Ante la primera detección pasa a liberación completa durante al menos 200 ms. Después inicia el retorno desde cero, limitando el aumento a una unidad normalizada por segundo y sin superar la petición del PID. Cuando alcanza esa petición y la salida del PID es compatible con la orden enviada, la intervención queda finalizada y el PID vuelve a determinar la orden completa.

Una reducción solicitada por el PID no se retrasa. El límite solo frena el aumento durante el retorno. El servo recibe grados enteros, de modo que limitar una orden continua no elimina sus pasos de un grado.

Esta primera versión permite una intervención por ensayo. Un ensayo nuevo reinicia sus estados. El rearme automático dentro del mismo ensayo sigue pendiente. Las detecciones posteriores pueden quedar registradas, pero no producen otra liberación.

Durante la liberación se pausa el PID conservando la integral. Se reinician sus tiempos e historial derivativo para reanudar sin integrar los 200 ms suspendidos ni generar un salto derivativo. El paso 4 reajusta la integral durante el retorno. El límite de aumento controla la orden enviada y el ajuste de integral prepara al PID para recuperar el mando.

Una cancelación, un fallo o el final del ensayo conservan prioridad. Si la medición no es confiable al terminar la duración mínima, no se devuelve el mando a partir de esos datos. Se conserva la acción liberada y el manejo existente de medición decide recuperación o terminación.

La referencia continuaría con su tiempo original. Una intervención no reiniciaría la curva para ocultar la desviación. Tras una perturbación fuerte, liberar el freno puede evitar añadir más frenado, pero no garantiza recuperar la trayectoria. El análisis deberá conservar y mostrar esa diferencia.

El detector tampoco distinguiría si la caída la produjo la zapata o una fuerza externa. Una perturbación de frenado sirve para explorar la reacción, pero la intervención solo puede modificar la orden del servo existente.

## 7. Cómo se coordina la integral del PID

En el controlador se usa `error = velocidad medida − referencia`.

Si la referencia pide 900 RPM y una perturbación deja el disco en 700 RPM, el error es −200 RPM. Ese signo pide reducir el frenado. El PID no debería incrementar el freno por ese error negativo.

El problema es la memoria acumulada. La integral podría contener una contribución positiva importante de instantes anteriores. Además, durante la intervención el PID ya no decide la orden final. Si sigue integrando como si conservara el mando, puede preparar una acción que no corresponde a lo aplicado.

Congelar la integral evita que cambie, pero conserva su valor anterior. Reiniciarla a cero tampoco garantiza un regreso suave, porque siguen presentes la anticipación y los demás términos del controlador.

**El objetivo es que el PID regrese con una orden compatible con la que se venía aplicando.** Para entenderlo, podemos escribir su suma antes de limitarla.

```text
Orden solicitada = anticipación + proporcional + integral + derivada
```

La coordinación implementada ajusta la integral en cada cálculo durante el retorno para aproximar la acción aplicada.

```text
Integral de regreso ≈ acción aplicada − anticipación − proporcional − derivada
```

La acción aplicada de esta expresión es la orden normalizada enviada al freno, no una fuerza de contacto medida. Se usa la orden resultante de la conversión a grados enteros para el servo. Los límites de la integral y del actuador pueden impedir una coincidencia exacta. Si ocurre, el retorno permanece limitado y se registra la diferencia entre la salida del PID y esa orden.

Por ejemplo, si la anticipación vale 0,3, P vale 0,2 y D vale cero, una orden enviada de cero requiere I igual a −0,5. Dejar I en cero conservaría una petición de frenado de 0,5.

El ajuste externo admite I entre −1 y 1, incluso sin anticipación. Ese rango se conserva en los cálculos posteriores a la intervención para que una compensación negativa no desaparezca al devolver el mando. Un ensayo nuevo reinicia ese comportamiento. Ki no se modifica. Si Ki vale cero, el ajuste externo puede fijar una compensación que después no se descargará por integración del error.

No basta con agotar el tiempo de liberación para devolver el mando. Primero se ejecuta el retorno limitado. Para terminarlo, la orden seleccionada debe haber alcanzado la petición del PID y su salida limitada debe coincidir con la orden enviada dentro de una tolerancia numérica de 0,000001. Esta comprobación evita que una integral sin compensar se acepte como un regreso coordinado. No garantiza que la velocidad haya vuelto a la referencia.

También deben mantenerse coherentes los tiempos y el historial de medición del PID. La pausa de liberación reinicia los tiempos y la memoria derivativa. Si se pierde medición durante el retorno, se pausa también el avance de su rampa para no acumular un aumento de frenado por el tiempo sin datos.

El firmware actual ya limita la acumulación de integral cuando su propia salida satura. La protección introduce otro caso, en el que la orden final puede ser distinta de la solicitada por el PID. El seguimiento de acción del paso 4 cubre esa coordinación adicional durante el retorno.

## 8. Qué tendría que demostrar una prueba

La versión actual permite ejecutar el detector como observador. El PID sigue siendo el único que actúa y quedan registrados los candidatos y detecciones. La primera prueba física debe revisar si distingue las caídas de interés sin activarse repetidamente durante un frenado normal.

Después se habilitaría la actuación para comprobar tres cosas por separado. Que detecta la caída, que modifica la orden del freno y que devuelve el control al PID sin recuperar bruscamente una acción anterior.

Conviene comparar ensayos equivalentes con la función activada y desactivada. Las capturas deben permitir revisar la velocidad, la referencia, las órdenes solicitada y aplicada, la integral y los momentos de intervención y regreso. Reducir el error de seguimiento no sería por sí solo prueba suficiente de que la protección funciona mejor.

La pregunta final es concreta. Ante una caída excesivamente brusca, ¿la protección evita seguir aplicando un frenado innecesario y permite continuar el ensayo sin introducir una nueva intervención brusca al regresar al PID?

## 9. Cómo se observa y qué falta

Las constantes de `proyecto2/firmware/freno abs/include/configuracion.h` fijan Solo observar al arrancar. Con el firmware del paso 5, la aplicación de escritorio permite elegir Desactivado, Solo observar o Actuar y ajustar los parámetros entre ensayos. El detector comienza en los ensayos PID y reinicia su historial para cada ensayo. No observa ensayos de ángulo fijo. Los cambios se conservan en RAM hasta reiniciar la placa.

Los eventos empiezan por `AB_OBS_` y la captura existente los guarda en su CSV de eventos. Registran los parámetros, el comienzo de un candidato, su descarte, la detección y el fin del episodio. En cada detección incluyen las velocidades y referencias usadas, el exceso, los tiempos y la acción previa. Las escalas y los motivos numéricos están explicados en `AJUSTE_ANTIBLOQUEO.md`.

Las pruebas de host comprueban el detector, el guardado de eventos y una secuencia con caída rápida. Esa secuencia produce los mismos valores de proporcional, integral y derivada y las mismas órdenes al servo con el observador activado y desactivado, tanto a 20 como a 50 ms. Es una comprobación con reloj y sensor simulados. La transmisión serial consume tiempo real en la ESP32 y su efecto debe revisarse en la maqueta.

Ya están implementados el historial, la confirmación, la liberación completa temporizada y el regreso con aumento limitado. La constante `antibloqueoActuacionHabilitada` permanece en `false`. Los valores iniciales son `antibloqueoLiberacionUs = 200000` y `antibloqueoAumentoPorSegundo = 1.0f`.

La actuación agrega eventos de inicio de liberación, inicio y fin del retorno, integral conservada y reajustada, límites y diferencia entre salida y orden enviada. Las pruebas de host verifican la orden liberada, la pausa y el regreso a 20 y 50 ms. Esto no prueba el movimiento físico de la zapata.

Los controles y la revisión de capturas ya están implementados. El rearme automático dentro del mismo ensayo queda como una posible ampliación, mientras esta versión permite una intervención por ensayo. Los umbrales y el comportamiento físico siguen pendientes de validar.


## 10. Cómo se confirma y se revisa desde la aplicación

La aplicación envía los ajustes a un borrador del firmware. La placa los valida juntos y solo entonces sustituye su configuración vigente. Rechaza los cambios durante un ensayo o si un parámetro queda fuera de rango. La tolerancia y el hueco máximo no pueden superar el intervalo de observación.

Los valores confirmados llegan entre `AB_CFG_INICIO` y `AB_CFG_FIN`, con versión 1. La aplicación exige los nueve campos completos, sin duplicados, antes de mostrar la nueva configuración. Un envío sin respuesta, distinto del esperado, rechazado o interrumpido por reinicio queda sin confirmar. El inicio de un ensayo registra también el conjunto vigente en sus eventos.

El grupo Antibloqueo muestra el modo confirmado, las modificaciones pendientes y la fase actual. Su vista de capturas traduce los eventos a una tabla, sin enviar comandos ni alterar los CSV. Se distinguen los candidatos, las detecciones, la liberación ordenada y la devolución del mando. Las detecciones no demuestran bloqueo físico y una devolución del mando no demuestra recuperación de la referencia.

Los pasos 1 a 5 quedan implementados en software. El paso 6 sigue siendo la prueba física para revisar umbrales, duración, recorrido del servo, temporización y utilidad de la protección. La aplicación no sustituye esa comprobación.
