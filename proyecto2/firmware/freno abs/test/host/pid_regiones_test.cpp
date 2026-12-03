#include "Arduino.h"
#include "control_pid.h"
#include "ensayos.h"
#include "pid.h"
#include <cassert>
#include <cmath>
#include <iostream>

uint64_t relojUs=0;
void (*interrupcion)()=nullptr;
std::vector<std::string> gpio;
std::vector<int> posiciones;
Puerto Serial;
void setup(); void loop();
void comando(const std::string &s) { Serial.entrada=s+"\n"; loop(); }
void marca(uint32_t periodo) { relojUs+=periodo; emitirMarcaPrueba(); loop(); }
int contar(const std::string &s) {
  int n=0; size_t desde=0;
  while ((desde=Serial.salida.find(s,desde))!=std::string::npos) { ++n; desde+=s.size(); }
  return n;
}

int main() {
  PID::Controlador c;
  assert(c.configurar({.001f,.001f,0,.1f,20000,100000}));
  assert(c.actualizar(900,{1000,1000,true},1000,.5f,true));
  const float anterior=c.leer().solicitada;
  assert(c.cambiarGanancias(.002f,.001f,0));
  assert(c.actualizar(900,{1000,1000,true},21000,.5f,true));
  assert(c.leer().dtUs==20000); // No se reinicia el reloj del controlador.
  assert(std::fabs(c.leer().solicitada-anterior)<.003f);
  assert(!c.cambiarGanancias(NAN,.001f,0));

  setup();
  comando("baja_kp0.003");
  comando("region_umbral800");
  comando("region_banda50");
  comando("region_on");
  assert(ControlPID::regionesHabilitadas());
  assert(ControlPID::leerGananciasRegion(false).kp==.003f);
  assert(contar("PID_REGION_MODO,1")>=1);
  comando("preparar");
  for(int i=0;i<7;++i) marca(8000);
  comando("pid");
  assert(Ensayos::leerEstado()==Ensayos::Estado::Pid);
  for(int i=0;i<12;++i) marca(8000);
  assert(contar("PID_REGION_CAMBIO,1")==1);
  for(int i=0;i<12;++i) marca(12000); // 833 RPM: dentro de la banda.
  assert(contar("PID_REGION_CAMBIO,0")==0);
  for(int i=0;i<12;++i) marca(14000); // 714 RPM: cambia a baja.
  assert(contar("PID_REGION_CAMBIO,0")==1);
  for(int i=0;i<12;++i) marca(12000);
  assert(contar("PID_REGION_CAMBIO,1")==1); // No oscila cerca del umbral.
  for(int i=0;i<12;++i) marca(10000); // 1000 RPM: vuelve a alta.
  assert(contar("PID_REGION_CAMBIO,1")==2);
  comando("baja_kp0.008");
  assert(contar("PID_REGION_RECHAZADA,2")>=1);
  assert(ControlPID::leerGananciasRegion(false).kp==.003f);
  comando("cancelar");
  comando("region_off");
  assert(!ControlPID::regionesHabilitadas());
  std::cout << "Regiones PID, histeresis y cambio continuo correctos\n";
}
