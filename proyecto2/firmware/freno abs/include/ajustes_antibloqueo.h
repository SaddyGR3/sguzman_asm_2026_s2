#pragma once
#include "configuracion.h"
namespace Antibloqueo {
// Tiempos en ms, velocidades en RPM y aumento en milesimas de accion por segundo.
struct Ajustes {
  int modo, ventana, tolerancia, confirmacion, hueco, exceso, minima, liberacion, aumento;
};
inline Ajustes iniciales() {
  return {::Configuracion::antibloqueoObservadorHabilitado ?
      (::Configuracion::antibloqueoActuacionHabilitada ? 2 : 1) : 0,
      static_cast<int>(::Configuracion::antibloqueoVentanaUs / 1000),
      static_cast<int>(::Configuracion::antibloqueoToleranciaUs / 1000),
      static_cast<int>(::Configuracion::antibloqueoConfirmacionUs / 1000),
      static_cast<int>(::Configuracion::antibloqueoHuecoMaximoUs / 1000),
      static_cast<int>(::Configuracion::antibloqueoExcesoRpm),
      static_cast<int>(::Configuracion::antibloqueoMinimaPreviaRpm),
      static_cast<int>(::Configuracion::antibloqueoLiberacionUs / 1000),
      static_cast<int>(::Configuracion::antibloqueoAumentoPorSegundo * 1000)};
}
inline bool validos(const Ajustes &a) {
  return a.modo >= 0 && a.modo <= 2 && a.ventana >= 50 && a.ventana <= 1000 &&
      a.tolerancia >= 0 && a.tolerancia <= a.ventana && a.confirmacion >= 1 &&
      a.confirmacion <= 1000 && a.hueco >= 1 && a.hueco <= a.ventana &&
      a.exceso >= 1 && a.exceso <= 2000 && a.minima >= 0 && a.minima <= 5000 &&
      a.liberacion >= 1 && a.liberacion <= 2000 && a.aumento >= 1 && a.aumento <= 10000;
}
}
