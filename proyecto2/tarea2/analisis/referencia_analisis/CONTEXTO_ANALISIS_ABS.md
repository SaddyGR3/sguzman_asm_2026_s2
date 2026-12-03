# Proyecto 2 (ABS): contexto completo del modelo, el análisis Laplace/Z y las pruebas

Documento de traspaso. La idea es que alguien que no estuvo en las sesiones pueda recalcular el modelo, repetir el análisis de polos y ceros o tomar pruebas nuevas comparables con las que ya hicimos.

Datos y fechas: barrido de ángulos el 30 nov 2026; ajuste, comparación final y validación el 1 dic 2026.

---

## 1. El banco

| Elemento | Detalle |
|---|---|
| Disco | MDF, 12 cm, **6 ventanas desiguales** |
| Motor | CD a **5,0 V** (a 4,75 V no llega a 1400 RPM). Se **apaga** antes de cada ensayo; solo lleva el disco a la velocidad inicial |
| Freno | Servo **SG90** que empuja una zapata de **esponja con malla de tape** contra la cara del disco |
| Sensor | **KY-033** (infrarrojo reflectivo), un pulso por ventana |
| Controlador | **ESP32**; firmware en `proyecto2/firmware/freno abs/` (PlatformIO) |
| App | `proyecto2/tarea2/herramientas/banco_frenado.py` (escritorio, PyQt). Guarda las capturas en `proyecto2/tarea2/capturas/escritorio/` |

### Ángulo y acción
- **45°** = freno liberado (la zapata no roza). **32°** = freno máximo permitido por el firmware.
- Acción normalizada: **u ∈ [0, 1]**, con **θ = 45° − 13°·u** (u = 0 → 45°, u = 1 → 32°).
- El servo recibe **grados enteros**: θ_cmd = round(45 − 13u). Un grado equivale a Δu ≈ 0,077.
- Zona muerta: de 45° a ~38° casi no frena.

### Medición de velocidad (firmware `medicion.cpp`)
- RPM = 60·10⁶ / (suma en µs de los **últimos 6 intervalos**). Es una vuelta completa, lo que cancela la desigualdad de las ventanas. Se actualiza en cada pulso.
- Tasa de datos: un dato cada 7,7 ms a 1300 RPM y cada 33 ms a 300 RPM.
- Retardo efectivo (media vuelta): ~23 ms a 1300 RPM y ~100 ms a 300 RPM. La ventana completa dura 46 ms y 200 ms.
- Después de 1 s sin pulsos, la velocidad se declara cero.
- **Fusión de pulsos (PR #37):** un pulso falso parte un intervalo real en dos. El firmware guarda el fragmento corto y lo suma con el siguiente si la suma está entre 0,8 y 1,5 veces el **mismo hueco** de la vuelta anterior. Evento `MEDICION_PULSO_FUSIONADO`.
- **Filtro del PID:** rechaza lecturas que **suben** más de 150 RPM respecto a la última aceptada (`PID_LECTURA_RECHAZADA_RPM`) y conserva la acción y la integral.
- **Origen de los pulsos falsos:** a baja velocidad y con freno fuerte, la zapata empuja el disco de un solo lado y lo hace cabecear. El borde de la ventana pasa lento y la señal cruza dos veces el umbral. **Con el sensor alineado** (en la línea radial que va del centro del disco a los huecos, mirando de frente al disco) hubo **cero rechazos** en 3 corridas.

### Procedimiento de cada ensayo (importante para repetir pruebas)
1. Antes de **cada** corrida, apretar o reacomodar la esponja a mano con el servo en 45°. La esponja se aplasta con el uso (ver §3.3).
2. Elegir el perfil en la app:
   - **1300**: el motor sube a 1400 RPM, se apaga y el ensayo empieza al bajar a 1300.
   - **1100**: corte en 1200, inicio en 1100.
3. Ciclo fijo: ángulo y duración (usamos **35° y 12 s**).
   PID: figura de referencia + duración (usamos **lineal, 6 s**; termina cuando el disco para).
4. Después de reiniciar la placa (subir firmware), **volver a enviar las ganancias 0,005 / 0,008 / 0**, porque por defecto vuelve a 0,005/0,004/0. Revisar también el perfil.
5. Para iniciar una captura nueva sin cerrar la app: Desconectar → Conectar ESP32.

---

## 2. Formato de las capturas

Las líneas del serial (y de los archivos de la app) son:

- `#EVENT,<ms_placa>,<NOMBRE>,<valor>`. Los eventos útiles son:
  - Inicio: `ENSAYO_FIJO_INICIO`, `ENSAYO_PID_INICIO`.
  - Datos del ensayo: `RPM_INICIAL_X100` (RPM×100), `SERVO_CMD` (grados).
  - Cierre: `FIN_DURACION`, `FIN_DURACION_SIN_SENAL`, `ENSAYO_PID_FIN_PARADA`, `PID_FIN_NO_CONFIRMADO`.
  - Medición: `MEDICION_PULSO_FUSIONADO`, `PID_LECTURA_RECHAZADA_RPM`.
- `#DIAG,...`: diagnóstico periódico. Columnas usadas (índice desde 0, separando por comas):
  - `f[3]` RPM filtrada
  - `f[12]` estado (`FIJO`/`PID`)
  - `f[14]` ms desde el inicio del ensayo
  - `f[15]` referencia
  - `f[16]` error
  - `f[17]` u solicitada
  - `f[18]`/`f[19]` u limitada / aplicada
- Líneas de 3 columnas sin `#`: `t_ms,rpm,...`. Son la serie de velocidad de los ensayos de ciclo fijo, y las usan los scripts de ajuste del freno.

Para encontrar una corrida en las capturas usando el "ms placa" del índice:
```
grep -rl "#EVENT,<ms placa>,ENSAYO_" proyecto2/tarea2/capturas/escritorio/
```
El índice completo de las 92 corridas está en el proyecto "abs": `claude/indice_corridas.md`.
Las series muestreadas están en los archivos `corridas_finales.csv` (columnas `bloque,ms_placa,t_ms,ref,rpm,err,u`, cada 100 ms) y `corridas_30nov.csv` (cada 200 ms).

---

## 3. Modelo de la planta

Variable: **n = velocidad en RPM**. Durante el ensayo el motor está apagado; la única entrada es el freno.

### 3.1 Giro libre (freno en 45°)
**dn/dt = −a − b·n**
- **a = 41,34 RPM/s** (fricción de Coulomb, constante)
- **b = 0,05481 1/s** (fricción viscosa) → τ = 1/b = **18,2 s**, polo libre s = −0,0548
- Solución: n(t) = (n₀ + a/b)·e^(−bt) − a/b
- Ajuste con las corridas c3 + c4: RMSE 5,0 RPM. Validación con corridas independientes: c5 12,7; 21:20 7,4; c6 a 5 V 10,5 RPM.
- Script: `claude/ajustar_giro_libre.py` (proyecto "abs").

### 3.2 Freno con ángulo fijo
**dn/dt = −(a + c0(θ)) − (b + c1(θ))·n**

La forma c0 + c1·n ajusta con RMSE de 3 a 10 RPM en todos los ángulos. Con un solo c constante quedaba en 20–34 RPM. El término c1·n hace que el freno pierda fuerza a baja velocidad.

Ajustes por corrida (barrido del 30 nov, ciclo fijo desde 1300 RPM, script `freno.py`, §7):

| θ | Corrida | c0 (RPM/s) | c1 (1/s) | RMSE ajuste (RPM) |
|---|---|---|---|---|
| 30° | f30a / f30b | 264 / 265 | 0,298 / 0,260 | 13,5 / 12,9 |
| 32° | f32a / f32b / f32c | 176 / 184 / 152 | 0,197 / 0,165 / 0,155 | 9,6 / 7,1 / 4,8 |
| 34° | f34a / f34b / f34c | 140 / 132 / 79 | 0,103 / 0,100 / 0,063 | 6,0 / 4,6 / 3,6 |
| 35° | f35a / f35b | 63 / 58 | 0,033 / 0,029 | 2,6 / 2,4 |
| 35° (esponja gastada) | f35c / f35d / f35e | 17 / 35 / 22 | 0,008 / 0,020 / 0,009 | 3,2 / 3,4 / 3,1 |
| 35° (con tape) | f35t | 56 | 0,052 | 4,7 |
| 36° | f36a / f36b | 27 / 24 | 0,010 / 0,010 | 3,3 / 3,1 |
| 37° | f37a | 8 | 0,004 | 4,0 |
| 38° | f38a | 3 | 0,001 | 4,4 |

f33a/f33b dieron valores iguales a 35°: probablemente están mal etiquetadas o se hicieron con la esponja aplastada. **No usarlas.**

**Valores promedio usados en la simulación** (esponja nueva), interpolados linealmente en θ:

| θ | 30° | 32° | 34° | 35° | 36° | 37° | 38° | 45° |
|---|---|---|---|---|---|---|---|---|
| c0 (RPM/s) | 264 | 171 | 117 | 60,5 | 25,5 | 8 | 3 | 0 |
| c1 (1/s) | 0,279 | 0,172 | 0,089 | 0,031 | 0,010 | 0,004 | 0,001 | 0 |

Desaceleración adicional media del barrido original, en RPM/s: 38° 2 · 37° 8 · 36° 31 · 35° 80 · 34° 200 · 32° 296 · 30° 492.

### 3.3 La ganancia del freno cambia con el uso (esponja viscoelástica)
- Las frenadas fuertes (32–34°) aplastan la esponja y los ángulos suaves pierden mucho freno. Se recupera con reposo o apretándola a mano.
- 35° a lo largo de una sesión, en RPM/s: 80 → 22 → 47 → 28 → 87 (con tape) → 13 (servo corrido) → 212–225 → 73–80 (zapata reposicionada) → 35 (después de usar 34°/32°) → 73 (después de apretar la esponja).
- Los ángulos fuertes son estables (34°: 206/182; 32°: 360/338). Los suaves no lo son.
- Consecuencia: la planta tiene ganancia variable en el tiempo y dependiente del historial. Un ángulo fijo (lazo abierto) no lo compensa; el integrador del PI sí.
- **Si se toman pruebas nuevas, hay que rehacer la tabla de freno el mismo día y con el mismo montaje.**

### 3.4 Tabla de freno vigente en el firmware (`anticipacion.cpp`)
Desaceleración **adicional** a la del giro libre, medida el 1 dic (00:45–01:00) después de reajustar el servo y la zapata:

| θ | Medido (RPM/s) | Valor en la anticipación | Tiempo promedio de frenado desde 1300 RPM (s) |
|---|---|---|---|
| 45° (libre) | 0 | 0 | 17,5 ± 0,5 (5 corridas, 30 nov) |
| 37° | ~0 | **0** (borde de la zona muerta) | 14,8 (1 corrida, 30 nov) |
| 36° | 10 / 14 | **12** | 14,8 ± 0,4 (2 corridas) |
| 35° | 73 (esponja fresca) | **73** | 8,7 ± 0,4 (5 corridas: 01:01, A-control, B1, B3, B5) |
| 34° | 206 / 182 | **206** | 4,6 ± 0,3 (2 corridas) |
| 32° | 360 / 338 | **360** | 2,8 ± 0,0 (2 corridas) |

Tiempo de frenado = desde el inicio del ensayo (cruce de 1300 RPM con el motor apagado) hasta la última lectura válida. La medición se corta cuando el disco baja de ~60–100 RPM, así que es prácticamente el tiempo hasta que se detiene. Corridas tomadas del índice (`claude/indice_corridas.md`): las del 1 dic 00:49 para 36°, 34° y 32°, y las de esponja fresca para 35°. A 1100 RPM el fijo de 35° tardó 5,8 ± 0,8 s (C1, C3, C5).

Entre puntos se interpola linealmente. Para 34° y 32° se tomó el valor más alto (margen conservador). Con esta tabla, la recta de 6 s desde 1300 arranca en ~35°.

**Cómo remedir un punto de la tabla:** correr un ciclo fijo al ángulo θ desde 1300 RPM y ajustar c0 + c1·n con `freno.py`. Si el ajuste solo admite una c constante, el valor de la tabla es c (RPM/s). Si es c0 + c1·n, usar c0 + c1·n̄ con n̄ de la zona de interés, ~700–900 RPM.

### 3.5 Condiciones de validez del modelo
- Esponja reacomodada antes de la corrida.
- Ángulos de 33° a 36° (la zona donde trabaja el PID; u ≈ 0,6–0,9).
- Velocidad mayor a ~300 RPM. Debajo de eso el término c1·n se apaga, el freno máximo ya no alcanza la recta, el actuador satura y la medición se retrasa.

---

## 4. Análisis en Laplace y en Z

### 4.1 Linealización (función de transferencia local)
- No lineal: dn/dt = −a − b·n − D(u, n), con D = c0(θ) + c1(θ)·n y θ = 45 − 13u.
- Alrededor de un punto (n̄, ū), con desviaciones δn y δu:
  **δṅ = −(b + c1)·δn − K·δu**
- **G(s) = δN/δU = −K / (s + p)**, con:
  - **p = b + c1(θ̄)**: polo de la planta, en 1/s.
  - **K = ∂D/∂u**: pendiente local de la tabla de freno, en RPM/s por unidad de u. Se calcula como (Δ desaceleración entre dos ángulos vecinos) / (Δθ/13).
- Pendientes de la tabla de §3.4:
  - 36→35°: 61/0,0769 ≈ **793**
  - 35→34°: 133/0,0769 ≈ **1729**
  - 34→32°: 154/0,1538 ≈ **1001**
- Signo: el firmware usa **e = n − ref** y **u = C·e** (si va rápido, frena más). Por eso el lazo queda L(s) = K·C(s)/(s + p), con realimentación negativa normal, aunque G tenga signo negativo.

### 4.2 Discretización de la planta (ZOH, Ts = 20 ms)
**G(z) = −K(1 − α)/p / (z − α)**, con **α = e^(−p·Ts)**.

### 4.3 Puntos de operación analizados

| Punto | θ | u | c1 | p = b + c1 (1/s) | τ (s) | K | Polo z de la planta |
|---|---|---|---|---|---|---|---|
| suave | 35,5° | 0,73 | 0,020 | 0,075 | 13,4 | 793 | 0,99850 |
| medio | 34,5° | 0,81 | 0,060 | 0,115 | 8,7 | 1729 | 0,99771 |
| fuerte | 33° | 0,92 | 0,130 | 0,185 | 5,4 | 1001 | 0,99631 |

La planta es casi un integrador lento: su polo está muy cerca de s = 0, o de z = 1. La ganancia K cambia por un factor de ~2 entre puntos, así que no hay una sola G(s) válida para todo el recorrido.

### 4.4 Controlador
Ley implementada (firmware `pid.cpp`, `control_pid.cpp`, `anticipacion.cpp`):
```
e[k]  = n_medida[k] − ref[k]
I[k]  = I[k−1] + Ki·Ts·e[k]          (integral rectangular; solo si no satura en el sentido de e)
u[k]  = sat_[0,1]( u_ff[k] + Kp·e[k] + I[k] + Kd·D[k] )
θ[k]  = round(45 − 13·u[k])
```
- **Ts = 20 ms** (`periodoPidUs = 20000`); intervalo máximo 100 ms.
- **Anticipación (feedforward):** u_ff es la inversa de la tabla de §3.4 para la desaceleración adicional que pide la referencia, es decir, extra = −dref/dt − (a + b·ref). Para la recta de 6 s: extra = n₀/6 − a − b·ref. Si extra ≤ 0, u_ff = 0.
- **Anti-windup:** integración condicional (no acumula si la salida está saturada y el error empuja más hacia la saturación). I se acota a [−1, 1].
- **D:** sobre la medición (no sobre el error), con filtro de primer orden τ_D = 0,1 s. En la versión final **Kd = 0**.
- **Ganancias finales: Kp = 0,005, Ki = 0,008 (1/(RPM·s)), Kd = 0.**

En Laplace: **C(s) = Kp + Ki/s** → polo en s = 0, cero en **s = −Ki/Kp = −1,6 1/s**.
En Z (como está en el firmware): **C(z) = Kp + Ki·Ts·z/(z − 1) = ((Kp + Ki·Ts)·z − Kp)/(z − 1)** → polo en z = 1, cero en **z = Kp/(Kp + Ki·Ts) = 0,969**. Este cero equivale a e^(−1,6·0,02).

Justificación de Kd = 0: la medición ya es un promedio de una vuelta y tiene ruido de ±20 RPM por los huecos desiguales; la derivada lo amplifica y solo mueve más el servo (corrida A5). Además la planta local es de primer orden, así que el PI basta para ubicar los dos polos del lazo.

### 4.5 Lazo cerrado continuo (sin retardo)
Ecuación característica: **s² + (p + K·Kp)·s + K·Ki = 0**. Cero de lazo cerrado en s = −1,6.

| Punto | Polos | ωn (rad/s) | ζ |
|---|---|---|---|
| suave | −2,02 ± j1,50 | 2,52 | 0,80 |
| medio | −6,69 y −2,07 | 3,72 | 1,18 |
| fuerte | −2,59 ± j1,13 | 2,83 | 0,92 |

El lazo responde en ~0,4–0,5 s, contra 5–13 s de la planta sola.

### 4.6 Lazo cerrado en Z, con retardo
El retardo de medición y del servo se modela como z^(−d):

**(z − 1)(z − α)·z^d + K(1 − α)/p · ((Kp + Ki·Ts)·z − Kp) = 0**

- d = 2 (40 ms): alta velocidad (media vuelta de medición + servo).
- d = 6 (120 ms): cerca de 300 RPM.
- "Margen" = cuántas veces se puede multiplicar la ganancia del lazo antes de que algún polo llegue a |z| = 1.

| Punto | Retardo | Polos dominantes | |z| máx | Margen de ganancia |
|---|---|---|---|---|
| suave | 0 | 0,958 ± j0,028 | 0,959 | ×25 |
| suave | 40 ms | 0,953 ± j0,029 | 0,953 | ×7,5 |
| suave | 120 ms | 0,937 / 0,910 ± j0,072 | 0,937 | ×2,7 |
| medio | 0 | 0,961 / 0,859 | 0,961 | ×11 |
| medio | 40 ms | 0,962 / 0,697 ± j0,123 | 0,962 | ×3,4 |
| medio | 120 ms | 0,957 ± j0,196 | 0,977 | **×1,3** |
| fuerte | 0 | 0,947 ± j0,019 | 0,947 | ×20 |
| fuerte | 40 ms | 0,941 / 0,929 | 0,941 | ×5,9 |
| fuerte | 120 ms | 0,956 / 0,917 ± j0,125 | 0,956 | ×2,2 |

Lectura:
- Es estable en todos los puntos.
- El caso crítico es baja velocidad con freno medio (margen ×1,3), porque crece el retardo de medición. Coincide con lo medido: el seguimiento se daña debajo de ~300 RPM, y por eso las métricas usan ref > 300.

### 4.7 Justificación de Ts = 20 ms
- El SG90 recibe PWM a 50 Hz, es decir, una orden cada 20 ms; actualizar más rápido no cambia su posición.
- Los polos de lazo cerrado están en 2–7 rad/s → ω·Ts ≈ 0,04–0,14 rad, es decir, 1/(ω·Ts) ≈ 7–25 muestras por constante de tiempo. Además, fs = 50 Hz es unas 45 veces el ancho de banda del lazo (7 rad/s ≈ 1,1 Hz), por encima de la regla habitual de 20 veces.
- El sensor entrega un dato cada 7,7–33 ms, así que casi siempre hay una lectura nueva por periodo.

### 4.8 Oscilación observada y ciclo límite
- En las corridas PID, el error oscila ±20 RPM con periodo de 0,75–1,6 s.
- El modelo lineal predice polos amortiguados, así que no explica esa oscilación sostenida.
- Hipótesis respaldada por la simulación: es un **ciclo límite por cuantización del servo**. El servo solo acepta grados enteros, y 1° ≈ 60–130 RPM/s; el integrador brinca entre dos grados vecinos.
- En la simulación el periodo es ~0,1 s. En el banco es más largo, probablemente por histéresis y fricción estática del servo y de la esponja, que no están modeladas.

### 4.9 Cómo recalcular con datos nuevos
1. Remedir la tabla de freno (§3.4) y, si se puede, c1 por ángulo (§3.2).
2. Elegir los puntos de operación según dónde trabaja u en las corridas PID nuevas (media de la columna u).
3. Calcular K (pendiente local de la tabla) y p = b + c1. Si cambió la fricción libre, remedir a y b con `ajustar_giro_libre.py`.
4. Correr `polos.py` (§7) con esos valores y con las ganancias que se usen.

---

## 5. Validación del modelo (simulación vs medición)

**Qué se simuló** (`validar.py`, §7):
- Planta no lineal de §3.2 con los c0/c1 promedio.
- Controlador idéntico al del firmware: anticipación con la tabla de §3.4, PI con anti-windup, saturación y servo en grados enteros.
- Retardo del servo: 40 ms.
- Medición por vuelta con 6 huecos.
- Integración con paso de 1 ms.

Se comparó contra corridas que **no se usaron** en el ajuste (muestras con ref > 300):

| Caso | RMSE de seguimiento | u medio | Diferencia sim vs medida |
|---|---|---|---|
| Sim 1300 | 7,1 RPM (0,7 %) | 0,81 | — |
| ALIN1 | 13,6 | 0,76 | 13,4 RPM rms; u 0,08 |
| ALIN2 | 12,2 | 0,77 | 13,8 RPM rms; u 0,10 |
| Sim 1100 | 4,9 RPM (0,6 %) | 0,79 | — |
| C2 | 14,8 | 0,72 | 14,2 RPM rms; u 0,11 |
| C4 | 19,8 | 0,65 | 19,9 RPM rms; u 0,18 |
| C6 | 15,5 | 0,66 | 15,2 RPM rms; u 0,16 |

- El modelo predice la velocidad con 13–20 RPM rms (1–2 %).
- También reproduce la saturación final debajo de ~300 RPM.
- La simulación sigue mejor que la realidad. Lo que no modela es la variabilidad de la esponja (el 1 dic frenaba un poco más que el 30 nov), el ruido por huecos desiguales y la histéresis.

---

## 6. Pruebas realizadas

Métrica común para comparar:
- Error contra la **recta de 6 s** desde la RPM inicial (n₀·(1 − t/6)), solo en el tramo **ref > 300 RPM**.
- RMSE e IAE (con muestras cada 0,1 s).
- La app (PR #39) muestra al final de cada ensayo el **porcentaje de error promedio**: media de |e|/ref·100 con ref > 300.

### 6.1 Barrido de ángulos en lazo abierto (30 nov)
Ciclo fijo desde 1300 RPM a 45°, 38°, 37°, 36°, 35°, 34°, 33°, 32° y 30°. De aquí salen el modelo del freno (§3.2) y la Fig. 2 del paper. El disco para en ~3,2 s a 32°, ~4,3 s a 34°, ~8 s a 35° y ~17 s libre.

### 6.2 Primeras corridas PID (30 nov, antes de reajustar el servo)

| Hora | Montaje | Kp | Ki | RMSE | IAE | Servo movido | Saturado |
|---|---|---|---|---|---|---|---|
| 22:15 | sin tape | 0,005 | 0,004 | 15,4 | 119 | 56° | 43 % |
| 23:05 | tape | 0,010 | 0,004 | 11,6 | 59 | 138° | 34 % |
| 23:09 | tape | 0,010 | 0,004 | 15,2 | 58 | 162° | 37 % |
| 23:10 | tape | 0,010 | 0,004 | 13,8 | 65 | — | 38 % |
| 23:18 | tape | 0,005 | 0,004 | 10,5 | 43 | 74° | 23 % |

Con Kp 0,010 el servo salta entre 32° y 40° por el ruido de medición.

### 6.3 Ajuste final de ganancias (bloque A, 1 dic, 1300 RPM, lineal 6 s)

| Corrida | Kp / Ki / Kd | RMSE | IAE | Servo movido | Saturado |
|---|---|---|---|---|---|
| A1 | 0,005 / 0,004 / 0 | 15,2 | 70 | 80° | 24 % |
| A2 | 0,003 / 0,004 / 0 | 16,1 | 64 | 64° | 0 % |
| A3 | 0,005 / 0,008 / 0 | 14,7 | 64 | 68° | 25 % |
| A4 | 0,005 / 0,002 / 0 | 15,9 | 67 | 96° | 25 % |
| A5 | 0,005 / 0,004 / 0,0005 | 17,3 | 67 | 138° | 29 % |
| Conf. 1 | 0,005 / 0,008 / 0 | 17,4 | 81 | — | 1 % |
| Conf. 2 | 0,005 / 0,008 / 0 | 14,5 | 58 | — | 24 % |

En esta tabla el RMSE se calculó con el error del firmware (script `pidm.py`); en el índice sale con la recta y por eso difiere un poco.
Resultado: **Kp 0,005, Ki 0,008, Kd 0.**

### 6.4 Experimentos finales: ángulo fijo de 35° vs PID, 2 velocidades × 3 repeticiones, alternados

**Bloque B (1300 RPM):**

| Corrida | Tipo | RMSE | IAE | Sesgo | Última lectura (s) |
|---|---|---|---|---|---|
| B1 | Fijo 35° (12 s) | 112,0 | 394 | +85,6 | 9,2 |
| B2 | PID | 13,9 | 55 | +2,3 | 5,8 |
| B3 | Fijo 35° | 91,9 | 314 | +68,2 | 8,5 |
| B4 | PID | 11,1 | 44 | −0,5 | 5,4 |
| B5 | Fijo 35° | 113,7 | 409 | +89,0 | 9,0 |
| B6 | PID | 16,6 | 57 | +5,2 | 5,1 |

**Bloque C (1100 RPM):**

| Corrida | Tipo | RMSE | IAE | Sesgo | Última lectura (s) |
|---|---|---|---|---|---|
| C1 | Fijo 35° | 24,6 | 79 | +9,8 | 6,7 |
| C2 | PID | 14,8 | 53 | +0,3 | 5,0 |
| C3 | Fijo 35° | 97,0 | 393 | −88,5 | 5,1 |
| C4 | PID | 19,9 | 72 | −1,3 | 5,3 |
| C5 | Fijo 35° | 60,7 | 250 | −55,9 | 5,6 |
| C6 | PID | 15,4 | 57 | −3,8 | 5,5 |

**Resumen (media ± desviación estándar, n = 3):**

| n₀ | Control | RMSE (RPM) | IAE | Error medio | Parada (s) |
|---|---|---|---|---|---|
| 1300 | Fijo 35° | 105,9 ± 12,1 | 372 ± 51 | 16,3 % | 8,9 ± 0,4 |
| 1300 | PID | **13,9 ± 2,8** | **52 ± 7** | **1,6 %** | 5,4 ± 0,3 |
| 1100 | Fijo 35° | 60,8 ± 36,2 | 241 ± 157 | 10,1 % | 5,8 ± 0,8 |
| 1100 | PID | **16,7 ± 2,8** | **61 ± 10** | **2,3 %** | 5,2 ± 0,3 |

- Mientras ref > 300, el PID no saturó; debajo de ese valor llega a u = 1.
- El fijo a 35° fue muy irregular a 1100: con el mismo ángulo frenó de menos una vez y de más dos veces. Es evidencia directa de la ganancia variable de la esponja.

### 6.5 Otras corridas
- **Fusión de pulsos (FUS1–3, FUS5–7):** PID a 1300 con RMSE de 14 a 18. La medición se recupera después del pulso falso y llega hasta ~66 RPM.
- **SENSOR-SUJETO:** sensor sostenido con la mano; primera corrida sin rechazos. Llevó a encontrar el cabeceo del disco.
- **Exponencial (forma 2,0):** RMSE 25,7 a 1100 (8 % saturado) y 23,0 a 1300 (14 % saturado). Arranca saturada porque pide más freno del que da el actuador.
- **Sensor alineado (ALIN1/2):** PID lineal a 1300 con RMSE 13,7 y 12,2 y cero rechazos.

### 6.6 Qué tener en cuenta si se toman pruebas nuevas
- Reacomodar la esponja antes de **cada** corrida y alternar fijo/PID, para que el desgaste afecte a los dos por igual.
- Dejar el sensor alineado en la línea radial de los huecos, mirando de frente al disco.
- Si cambia el montaje (zapata, servo, esponja), **remedir la tabla de §3.4 antes del PID**. La anticipación depende de ella.
- Comparar siempre con la misma métrica: recta de 6 s, ref > 300, muestras cada 0,1 s.
- La menor duración del frenado **no** demuestra un mejor ABS. A 32° el disco para en ~3 s, pero lo hace con la desaceleración que impone la esponja, no la que se pide. Lo que importa es seguir una trayectoria alcanzable, con poca variabilidad y sin saturación prolongada.

---

## 7. Scripts

### 7.1 Ajuste del freno por ángulo (`freno.py` + `fit2lib.py`)
```python
# fit2lib.py
import sys,re,numpy as np
from scipy.optimize import least_squares
def load(path):
    t=[];n=[];t0=None
    for line in open(path):
        line=line.strip()
        m=re.match(r'#EVENT,(\d+),ENSAYO_FIJO_INICIO',line)
        if m: t0=int(m.group(1))
        if line.startswith('#') or not line: continue
        p=line.split(',')
        if len(p)==3:
            try: t.append(float(p[0]));n.append(float(p[1]))
            except: pass
    t=np.array(t);n=np.array(n)
    m=(t>=t0)&(n>=100); t=(t[m]-t[m][0])/1000; n=n[m]
    keep=np.r_[True,np.diff(n)!=0]; return t[keep],n[keep]
```
```python
# freno.py  (uso: python3 freno.py f35a.txt f34a.txt ...)
import sys,numpy as np
from scipy.optimize import least_squares
exec(open('fit2lib.py').read())
A,B=41.342,0.05481
def simlin(c0,c1,n0,t):
    aa,bb=A+c0,B+c1          # dn/dt = -(A+c0) - (B+c1) n
    return (n0+aa/bb)*np.exp(-bb*t)-aa/bb
for path in sys.argv[1:]:
    t,n=load(path)
    r=least_squares(lambda p: simlin(p[0],0,p[1],t)-n,[200,1290]); c,_=r.x; e1=np.sqrt(np.mean(r.fun**2))
    r2=least_squares(lambda p: simlin(p[0],p[1],p[2],t)-n,[130,0.1,1290]); c0,c1,_=r2.x; e2=np.sqrt(np.mean(r2.fun**2))
    print(f"{path}: c_const={c:.0f} (rmse {e1:.1f})  c0={c0:.0f} c1={c1:.3f} (rmse {e2:.1f})")
```

### 7.2 Métricas de un bloque fijo/PID contra la recta de 6 s (`bloqueb.py`)
```python
import math,sys
p=sys.argv[1]; runs=[];cur=None
for l in open(p):
    f=l.strip().split(',')
    if l.startswith('#EVENT') and f[2] in('ENSAYO_FIJO_INICIO','ENSAYO_PID_INICIO'):
        cur={'tipo':'FIJO' if 'FIJO' in f[2] else 'PID','id':f[3],'rows':[],'serv':[]};runs.append(cur)
    elif cur and l.startswith('#EVENT') and f[2]=='RPM_INICIAL_X100': cur['n0']=int(f[3])/100
    elif cur and l.startswith('#EVENT') and f[2]=='SERVO_CMD': cur['serv'].append(int(f[3]))
    elif cur and l.startswith('#EVENT') and ('FIN' in f[2]): cur['fin']=f[2]; cur=None
    elif cur and l.startswith('#DIAG') and f[12] in('FIJO','PID'):
        cur['rows'].append((int(f[14])/1000, None if f[3]=='nan' else float(f[3])))
for r in runs:
    n0=r['n0']; ref=lambda t: max(0,n0*(1-t/6))
    v=[(t,n) for t,n in r['rows'] if n is not None]
    sel=[(n-ref(t)) for t,n in v if ref(t)>300]
    rmse=math.sqrt(sum(e*e for e in sel)/len(sel)); iae=sum(abs(e) for e in sel)*0.1
    bias=sum(sel)/len(sel); tlast=max(t for t,n in v)
    mov=sum(abs(a-b) for a,b in zip(r['serv'][1:],r['serv'][:-1]))
    print(r['tipo'],r['id'],'RMSE',round(rmse,1),'IAE',round(iae),'sesgo',round(bias,1),'ult_lect',tlast,'servo_mov',mov,r.get('fin'))
```

### 7.3 Polos y ceros en Z con retardo (`polos.py`)
```python
import numpy as np
Ts=0.02; Kp=0.005; Ki=0.008; b=0.05481
# (nombre, angulo, u, c1, K)
puntos=[("suave",35.5,0.73,0.020,793),("medio",34.5,0.81,0.060,1729),("fuerte",33.0,0.92,0.130,1001)]
print("C(s): cero",-Ki/Kp,"  C(z): cero",Kp/(Kp+Ki*Ts))
for nom,th,u,c1,K in puntos:
    p=b+c1; a=np.exp(-p*Ts)
    print(nom,"polos continuos",np.round(np.roots([1,p+K*Kp,K*Ki]),2))
    Kd=K*(1-a)/p
    for d in (0,2,6):                      # retardo de d muestras de 20 ms
        den=np.polymul(np.polymul([1,-1],[1,-a]),np.r_[1,np.zeros(d)])
        num=np.r_[np.zeros(len(den)-2),Kd*(Kp+Ki*Ts),-Kd*Kp]
        r=np.roots(den+num); g=1.0
        while g<200:
            if max(abs(np.roots(den+g*num)))>=1: break
            g*=1.02
        print(f"  retardo {d*20} ms: |z|max={max(abs(r)):.4f} margen x{g:.1f}")
```

### 7.4 Simulación no lineal y validación (`validar.py`)
```python
import numpy as np,csv,collections
A,B=41.342,0.05481; Ts=0.02; Kp=0.005; Ki=0.008
ang=np.array([30,32,34,35,36,37,38,45])
C0=np.array([264,171,117,60.5,25.5,8,3,0]); C1=np.array([0.279,0.172,0.089,0.031,0.010,0.004,0.001,0])
def freno(th,n): return np.interp(th,ang,C0)+np.interp(th,ang,C1)*n      # planta (barrido 30 nov)
tang=np.array([32,34,35,36,37]); tdec=np.array([360,206,73,12,0])        # tabla de la anticipacion
def uff(extra):
    if extra<=0: return 0.0
    th=np.interp(extra,tdec[::-1],tang[::-1]); return (45-th)/13
def sim(n0,T=6.0,retardo_servo=0.04,dur=8):
    n=n0;t=0;dt=0.001;ang_pos=45.0;acc=0;rev=collections.deque();I=0;out=[];cola=collections.deque();meas=n0;tsig=0
    while t<dur and n>20:
        acc+=n/60*6*dt                       # 6 huecos por vuelta
        if acc>=1:
            acc-=1; rev.append(t)
            if len(rev)>7: rev.popleft()
            if len(rev)==7: meas=60/(rev[-1]-rev[0])   # RPM por vuelta completa
        if t>=tsig-1e-9:
            tsig+=Ts; ref=max(0,n0*(1-t/T)); e=meas-ref
            u_ff=uff(n0/T-A-B*ref); u=u_ff+Kp*e+I
            if not ((u>=1 and e>0) or (u<=0 and e<0)): I=np.clip(I+Ki*e*Ts,-1,1)
            u=min(1,max(0,u_ff+Kp*e+I))
            cola.append((t+retardo_servo,round(45-13*u))); out.append((t,ref,meas,u))
        while cola and cola[0][0]<=t: ang_pos=cola.popleft()[1]
        n+=(-A-B*n-freno(ang_pos,n))*dt; t+=dt
    return np.array(out)       # columnas: t, ref, rpm medida, u
```
Para comparar con una corrida real: leer `corridas_finales.csv`, filtrar el bloque (p. ej. `ALIN2`) y ref > 300, interpolar la simulación en los mismos tiempos y calcular la diferencia rms en RPM y en u.

---

## 8. Dónde está cada cosa

| Qué | Dónde |
|---|---|
| Firmware (PID, anticipación, medición) | `proyecto2/firmware/freno abs/src/` (`pid.cpp`, `control_pid.cpp`, `anticipacion.cpp`, `medicion.cpp`, `comandos.cpp`) |
| App de escritorio | `proyecto2/tarea2/herramientas/` (`banco_frenado.py`, `panel_frenado.py`, `escritorio/ventana.py`) |
| Capturas crudas | `proyecto2/tarea2/capturas/escritorio/` (en la máquina de Luis; pendiente de subir al repo) |
| Índice de las 92 corridas | Proyecto "abs": `claude/indice_corridas.md` |
| Series muestreadas | `corridas_finales.csv`, `corridas_30nov.csv` |
| Hallazgos de las sesiones | Proyecto "abs": `claude/hallazgos_proyecto2.md` |
| Polos y ceros / validación | Proyecto "abs": `claude/polos_ceros.md`, `claude/validacion_modelo.md` |
| Paper (borrador IEEE, 4 págs.) | `paper_proyecto2.zip` (`paper.tex` + `figs/`) |
| Flujo de Git | Ramas nuevas desde `development`; los PR van a **development**, nunca a master; no borrar ramas al hacer merge |
