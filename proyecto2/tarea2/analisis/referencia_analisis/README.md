# Scripts de referencia del análisis

Scripts con los que se calcularon el modelo, los polos y ceros, la validación y las métricas del paper. Sirven de referencia para implementar lo mismo en la app. El contexto completo está en `CONTEXTO_ANALISIS_ABS.md`.

| Script | Qué hace |
|---|---|
| `polos.py` | C(s) y C(z), polos de lazo cerrado en s y en z con retardo de 0, 40 y 120 ms, y margen de ganancia para los tres puntos de operación |
| `validar.py` | Simulación no lineal (planta medida + controlador del firmware) y comparación con una corrida real |
| `ajuste_freno.py` | Ajuste de c0 y c1 por ángulo desde corridas de ángulo fijo |
| `metricas_bloque.py` | RMSE, IAE, sesgo, última lectura y movimiento del servo de cada corrida de un serial, contra la recta común de 6 s (ref > 300 RPM) |

Dependencias: numpy; scipy solo para `ajuste_freno.py`.
