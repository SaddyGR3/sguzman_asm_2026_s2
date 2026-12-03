# Guía de implementación y evaluación de ganancias por regiones

El punto extra de control por regiones pide usar ganancias PID distintas según la velocidad y demostrar con datos qué cambia frente a ganancias fijas. El firmware contiene el mecanismo para dos regiones; el modo inicia apagado. Las corridas físicas del 2 de diciembre de 2026 confirman la conmutación a 800 ± 50 RPM, pero todavía no demuestran una mejora repetible frente al PI fijo. Los valores regionales que quedan como preset son un candidato experimental, no una sintonía óptima certificada.

## Qué se implementó

El controlador usa RPM **validada** para elegir región. Al comenzar, selecciona alta si RPM ≥ umbral y baja en caso contrario. Desde alta pasa a baja solo con RPM ≤ umbral − banda; desde baja vuelve a alta con RPM ≥ umbral + banda. Una lectura inválida no cambia la región. Así se evitan cambios repetidos cuando el sensor oscila cerca de la frontera.

El cambio conserva el tiempo, la derivada filtrada y la integral. Antes del siguiente cálculo traslada la contribución de P y D a la integral para mantener aproximadamente la orden anterior. La integral sigue limitada, por lo que un cambio grande de ganancias o una orden saturada aún pueden causar un salto. No se cambia el juego de ganancias mediante los comandos normales `kp`, `ki` y `kd` durante un ensayo: esos comandos siguen bloqueados y sirven para la comparación fija.

El firmware emite `PID_REGION_MODO` (0 fija, 1 regional), `PID_REGION_UMBRAL_RPM`, `PID_REGION_BANDA_RPM`, las seis ganancias `PID_ALTA_*` y `PID_BAJA_*` multiplicadas por un millón, `PID_REGION_CAMBIO` (1 alta, 0 baja) y `PID_REGION_RPM_X100` al seleccionar una región. Los cambios quedan en `eventos_*.csv` y el panel muestra el modo confirmado. El diagnóstico existente registra referencia, velocidad validada y acción cada 100 ms.

## Secuencia que seguiremos

1. **Cerrar la base física.** Confirmar seis ventanas detectadas por vuelta, rango seguro del servo, una referencia alcanzable y corridas PID fijas repetibles. Guardar la carpeta completa de captura y el estado del montaje. Las capturas del 2 de diciembre de 2026 muestran errores diferentes entre tramos y entre repeticiones; no bastan para afirmar que una pareja regional concreta mejora el control.
2. **Elegir una sola frontera.** Analizar varias corridas fijas con la misma referencia, duración y perfil inicial. Graficar error, RPM, acción y tiempo saturado por tramos. Poner la frontera donde cambie de forma repetible la respuesta del sistema, dejando datos suficientes a ambos lados. Empezar con una banda mayor que la variación observada de RPM cerca de ese punto. El valor de 800 ± 50 RPM es solo una configuración inicial para probar comandos y transiciones.
3. **Ajustar de una variable a la vez.** Partir de los valores fijos medidos. Copiarlos a alta y baja; modificar primero Kp de una región, luego Ki si persiste error, y dejar Kd en cero salvo que una medición limpia justifique probarlo. Mantener el periodo, la curva, la anticipación y los límites del servo. Si las dos regiones quedan iguales, el mecanismo funciona, pero no demuestra mejora por regiones.
4. **Comprobar transiciones.** Hacer una corrida corta dentro del rango calibrado. Verificar una selección inicial y un paso de alta a baja al desacelerar, sin alternancias cerca del umbral ni fallos de medición. Revisar `PID_REGION_CAMBIO`, `PID_REGION_RPM_X100`, el ángulo del servo y la acción aplicada antes y después. La respuesta a una lectura inválida debe conservar la región y la última acción.
5. **Comparar físicamente.** Hacer al menos tres corridas fijas y tres regionales con la misma curva, duración, periodo, perfil inicial, sensor, geometría y alimentación. Alternar el orden cuando sea posible. Registrar RPM inicial real y cualquier cambio del montaje. Una corrida terminada por fallo o cancelación se analiza por separado.
6. **Aceptar o descartar el ajuste.** Comparar MAE, RMSE, cobertura válida y acción en cada zona; revisar saltos del servo al cruzar la frontera. Conservar el modo regional solo si la mejora se repite sin oscilación ni pérdida de cobertura. Si no aparece una diferencia clara, documentar el resultado y dejar ganancias fijas.

## Comandos de la ESP32

La aplicación de escritorio incluye **Ganancias por regiones** y el panel web incluye una sección con el mismo nombre. Ambas permiten editar umbral, histéresis y las seis ganancias, guardar la configuración y elegir entre regiones y ganancias fijas. Guardar envía `region_off` antes de modificar los valores; hay que esperar que la ESP32 confirme los parámetros antes de pulsar **Activar regiones**. Los controles se bloquean durante un ensayo. La simulación no aplica este modo.

Los mismos comandos pueden enviarse completos con nueva línea desde la terminal o desde **Control manual y calibración → Comando del firmware** del panel. Solo se permite configurar entre ensayos. Cada comando devuelve eventos de confirmación o `PID_REGION_RECHAZADA`.

| Comando | Efecto |
|---|---|
| `regiones` | Consulta modo, umbral, banda y ambos juegos de ganancias. |
| `region_umbral800` | Fija el umbral en 800 RPM; rango admitido: 200–1200. |
| `region_banda50` | Fija una banda de ±50 RPM; rango: 10–200. |
| `alta_kp0.005`, `alta_ki0.004`, `alta_kd0` | Configura la región alta. |
| `baja_kp0.005`, `baja_ki0.004`, `baja_kd0` | Configura la región baja. |
| `region_on` / `region_off` | Activa regiones o vuelve a ganancias fijas. |
| `kp0.005`, `ki0.004`, `kd0` | Configura el juego fijo para la comparación. |

Kp y Ki admiten 0–0,1; Kd admite 0–0,01. Ambos juegos regionales necesitan al menos una ganancia positiva para activar el modo. Los comandos anteriores muestran **cómo cargar la misma configuración** en ambos tramos para verificar el mecanismo. Las ganancias regionales definitivas se elegirán con los ensayos del paso 3.

Ejemplo de puesta en marcha sin variar todavía la respuesta respecto al PI fijo:

```text
region_off
kp0.005
ki0.004
kd0
region_umbral800
region_banda50
alta_kp0.005
alta_ki0.004
alta_kd0
baja_kp0.005
baja_ki0.004
baja_kd0
regiones
region_on
regiones
```

Para la corrida fija equivalente, enviar `region_off`, consultar `regiones` y comenzar el mismo ciclo PID. El panel puede guardar varias corridas en una carpeta; el archivo de eventos identifica el modo de cada una.

## Análisis de dos corridas

El script `proyecto2/tarea2/herramientas/comparar_regiones.py` recibe las carpetas de captura fija y regional. Si una carpeta contiene varios ensayos PID, indicar su número en los eventos:

```sh
python3 proyecto2/tarea2/herramientas/comparar_regiones.py \
  RUTA_CAPTURA_FIJA RUTA_CAPTURA_REGIONAL \
  --fijas-numero 3 --regiones-numero 4 --salida resumen_regiones.json
```

El análisis exige dos capturas ESP32 con modo confirmado y las mismas condiciones principales. Compara muestras válidas en tiempos coincidentes. Separa las métricas por **RPM de referencia** para usar las mismas ventanas temporales en ambas corridas; el firmware conmuta por **RPM medida**, así que el instante real de cambio puede diferir. Los saltos de acción se estiman con las filas de diagnóstico cercanas al evento; a 100 ms pueden pasar por alto picos más breves. Revisar también `SERVO_CMD` y el video al justificar la transición.

## Resultados físicos y configuración de entrega · 2 de diciembre de 2026

Se separaron solo los ensayos **PID físicos** con referencia lineal, duración de 6 s, perfil de inicio de 1300 RPM y periodo de 20 ms. Las pruebas de freno fijo, la corrida regional de 12 s y la corrida exponencial no entran en esta comparación. La aplicación calcula el porcentaje promedio solo sobre diagnóstico con RPM reciente y referencia mayor de 300 RPM; una corrida puede tener huecos de medición fuera de ese conjunto.

| Configuración | Ensayos comparables | Error promedio de la aplicación | Observación |
|---|---:|---:|---|
| Fija, Kp 0,005; Ki 0,004; Kd 0 | 6 | Media 2,06 %; rango 1,48–2,57 % | Referencia básica. |
| Regional, alta Kp 0,007; Ki 0,004; baja Kp 0,005; Ki 0,004 | 3 | Media 2,22 %; rango 1,79–2,92 % | Perdió dos de tres comparaciones frente a una fija cercana. |
| Regional, alta Kp 0,005; Ki 0,004; baja Kp 0,005; Ki 0,008 | 3 | Media 1,96 %; rango 1,66–2,28 % | Mejor candidata regional probada; no hubo pareja fija intercalada en esta última sesión. |

Kd fue cero en todas estas configuraciones. Los tres ensayos de la última candidata están en `proyecto2/tarea2/capturas/escritorio/reales/20261202_215918_666580`, números **18, 19 y 20**. Terminaron con `ENSAYO_PID_FIN_PARADA` y registraron una selección inicial de región alta y un solo paso a baja a **748,61**, **745,72** y **744,06 RPM**. No hubo alternancia repetida de regiones. Las corridas fijas comparables más cercanas están en `20261202_215147_694535` (ensayo 16), `20261202_214129_853730` (ensayo 11), `20261202_211009_639548` (ensayo 2) y `20261202_204602_652333` (ensayo 11). Sus errores varían entre repeticiones y la fija 16 obtuvo 1,48 %. La diferencia de medias no prueba que la candidata regional mejore el control; también cambió la calidad de la medición entre corridas.

**Decisión de entrega:** conservar el PI fijo Kp 0,005, Ki 0,004, Kd 0 como modo de arranque y comparación. Dejar como preset regional experimental umbral 800 RPM, histéresis ±50 RPM, alta 0,005/0,004/0 y baja 0,005/0,008/0. El modo regional permanece apagado al arrancar y se activa explícitamente entre ensayos. Esta elección usa la mejor media de las configuraciones regionales ensayadas, sin presentarla como un óptimo demostrado. Un cambio de firmware en el repositorio no modifica la ESP32 ya cargada; hay que subir el nuevo binario para que esos valores sean los predeterminados tras reiniciar.

**Para el compañero y la defensa:** mostrar el evento `PID_REGION_MODO=1`, los dos eventos `PID_REGION_CAMBIO`, las RPM de cambio y la curva de la captura 18–20; explicar que el controlador conmuta por RPM **medida válida** y que la histéresis evita cambios repetidos. Comparar los errores y la cobertura, incluyendo las corridas menos favorables. Decir que el mecanismo está implementado y comprobado físicamente, mientras que una ventaja de desempeño todavía no se ha demostrado de forma repetible. El paquete [evidencia_regiones_20261202.tar.gz](evidencia_regiones_20261202.tar.gz) contiene `metadatos.json`, `eventos_1.csv`, `diagnostico_1.csv` y `datos_1.csv` de seis carpetas usadas en el análisis; permite rehacer la comparación sin añadir todas las capturas locales al commit. No incluye `serial.txt` ni `sensor_1.csv`. Las carpetas originales bajo `proyecto2/tarea2/capturas/` están ignoradas por Git y se comparten aparte si hace falta investigar la señal del sensor.

Por ejemplo, tras extraer el paquete en un directorio, el compañero puede comparar la fija 16 con la regional 19 mediante `comparar_regiones.py` y repetir con las regionales 18 y 20. Hay que mostrar las tres, no solo la más favorable. Los nombres de carpeta y números de ensayo de esta sección permiten seleccionar cada una sin mezclar las pruebas de calibración.

La lógica, los comandos, las dos interfaces, el registro y el comparador están implementados. Las pruebas host cubren histéresis, bloqueos y continuidad aproximada de la acción; la compilación para ESP32 pasó. El resultado físico confirma la función regional y delimita lo que puede afirmarse de su desempeño.
