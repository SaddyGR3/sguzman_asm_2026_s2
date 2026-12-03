#include "anticipacion.h"
#include "configuracion.h"
#include <math.h>
namespace Anticipacion {
float calcular(float rpm, float desaceleracion) {
  if (!isfinite(rpm) || !isfinite(desaceleracion) || rpm < 0 || desaceleracion < 0) return NAN;
  const float aporte = desaceleracion - (41.34f + 0.05481f * rpm);
  if (aporte <= 0) return 0;
  // Medida el 1 dic 2026 despues del reajuste del servo (ciclo fijo de 20 s desde ~1300 RPM).
  // 37 grados es el borde de contacto; 32 es el limite medido de la esponja.
  // 35 grados depende del estado de la esponja: 73 RPM/s con la esponja fresca.
  // Para 34 y 32 grados se usa el valor mas alto medido como margen conservador:
  // la anticipacion elige un angulo algo mas abierto y el integrador del PID
  // completa el freno, para no comprimir de mas la esponja.
  const float c[] = {0,12.0f,73.0f,206.0f,360.0f};
  const float grados[] = {37,36,35,34,32};
  float angulo = 32;
  for (int i=1;i<5;++i) {
    if (aporte <= c[i]) {
      angulo = grados[i-1] + (grados[i]-grados[i-1]) * (aporte-c[i-1])/(c[i]-c[i-1]);
      break;
    }
  }
  const float u = (Configuracion::anguloLiberado-angulo) /
      static_cast<float>(Configuracion::anguloLiberado-Configuracion::anguloMinimoEnsayo);
  return u < 0 ? 0 : (u > 1 ? 1 : u);
}
}
