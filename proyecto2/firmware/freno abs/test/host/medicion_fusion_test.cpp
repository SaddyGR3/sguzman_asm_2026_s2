#include "Arduino.h"
#include "configuracion.h"
#include "medicion.h"
#include <cassert>
#include <cmath>
#include <iostream>
uint64_t relojUs = 0;
void (*interrupcion)() = nullptr;
std::vector<std::string> gpio;
std::vector<int> posiciones;
Puerto Serial;
void setup();
void pulso(uint32_t periodo) {
  relojUs += periodo;
  emitirMarcaPrueba();
  Medicion::actualizar();
}
const uint32_t sectores[] = {30000,30000,30000,30000,30000,50000};
void estable() {
  Medicion::reiniciar();
  pulso(30000); // Ancla y seis intervalos: una vuelta completa de 200 ms.
  for (auto periodo : sectores) pulso(periodo);
  assert(Medicion::leerLectura().valida && Medicion::leerLectura().rpm == 300);
  Serial.salida.clear();
}
void continua(uint32_t vuelta = 200000) {
  const auto l = Medicion::leerLectura();
  assert(l.estado == Medicion::Estado::Reciente && l.valida && l.disponible);
  assert(l.periodoUs == vuelta);
  assert(std::fabs(l.rpm - 60000000.0f/vuelta) < .01f);
  assert(l.saltosRechazados == 0);
}
void sinFusion() { assert(Serial.salida.find("MEDICION_PULSO_FUSIONADO") == std::string::npos); }
int main(int argc, char **argv) {
  assert(argc == 2 && Configuracion::marcasPorVuelta == 6);
  setup();
  const std::string caso = argv[1];
  if (caso == "wrap") relojUs = static_cast<uint64_t>(UINT32_MAX) - 240000;
  estable();
  const auto anterior = Medicion::leerLectura();
  if (caso == "fusion" || caso == "wrap" || caso == "limite_inferior" || caso == "limite_superior") {
    const uint32_t fusion = caso == "limite_inferior" ? 24000 : caso == "limite_superior" ? 45000 : 30000;
    const uint32_t primera = caso == "fusion" || caso == "wrap" ? 12000 : 10000;
    pulso(primera);
    continua();
    assert(Medicion::leerLectura().instanteUs == anterior.instanteUs);
    sinFusion();
    pulso(fusion - primera);
    continua(170000 + fusion);
    assert(Medicion::leerLectura().instanteUs != anterior.instanteUs);
    assert(Serial.salida.find("MEDICION_PULSO_FUSIONADO," + std::to_string(fusion)) != std::string::npos);
    // El siguiente sector sigue en su sitio; la suma ocupa un solo hueco.
    for (int i = 1; i < 6; ++i) { pulso(sectores[i]); continua(170000 + fusion); }
    pulso(sectores[0]); continua();
  } else if (caso == "no_calza" || caso == "sostenido") {
    pulso(10000); continua();
    pulso(10000); // Suma de 20 ms < 0.8 * 30 ms: retoma ambos rechazos originales.
    auto l = Medicion::leerLectura();
    assert(l.estado == Medicion::Estado::Sospechosa && l.saltosRechazados == 2);
    sinFusion();
    if (caso == "sostenido") {
      pulso(10000); // Tercera confirmacion; aun debe completar la vuelta nueva.
      assert(!Medicion::leerLectura().valida);
      for (int i = 1; i < 6; ++i) pulso(10000);
      l = Medicion::leerLectura();
      assert(l.valida && l.rpm == 1000 && l.saltosRechazados == 2);
      sinFusion();
    } else {
      for (auto periodo : sectores) pulso(periodo);
      l = Medicion::leerLectura();
      assert(l.valida && l.rpm == 300 && l.saltosRechazados == 2);
    }
  } else if (caso == "no_calza_superior") {
    pulso(12000); continua();
    pulso(34000); // 46 ms > 1.5 * 30 ms: no fusionar aunque el segundo sea normal.
    assert(!Medicion::leerLectura().valida && Medicion::leerLectura().saltosRechazados == 1);
    sinFusion();
    for (int i = 1; i < 6; ++i) pulso(30000);
    assert(Medicion::leerLectura().valida);
  } else if (caso == "reinicio" || caso == "silencio" || caso == "desbordamiento" || caso == "caducidad_wrap") {
    pulso(12000); continua();
    if (caso == "reinicio") Medicion::reiniciar();
    else if (caso == "desbordamiento") {
      for (uint32_t i = 0; i < Configuracion::capacidadColaPulsos + 4; ++i) {
        relojUs += 10000; emitirMarcaPrueba();
      }
      Medicion::actualizar();
      assert(Medicion::leerLectura().estado == Medicion::Estado::Desbordamiento);
    } else {
      relojUs += caso == "caducidad_wrap" ? static_cast<uint64_t>(UINT32_MAX) + 1000000 : 1000001;
      Medicion::actualizar();
      assert(Medicion::leerLectura().estado == Medicion::Estado::SinSenal);
    }
    pulso(18000); // No usar el fragmento guardado antes de la interrupcion.
    assert(!Medicion::leerLectura().valida);
    sinFusion();
    for (auto periodo : sectores) pulso(periodo);
    assert(Medicion::leerLectura().valida && Medicion::leerLectura().rpm == 300);
    sinFusion();
  } else assert(false);
  std::cout << "Fusion de pulsos " << caso << " correcta\n";
}
