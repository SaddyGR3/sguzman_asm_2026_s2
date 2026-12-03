#include "Arduino.h"
#include "control_pid.h"
#include "ensayos.h"
#include "freno.h"
#include "motor.h"
#include <cassert>
#include <cmath>
#include <iostream>
uint64_t relojUs=0;
void (*interrupcion)()=nullptr;
std::vector<std::string> gpio;
std::vector<int> posiciones;
Puerto Serial;
void setup(); void loop();
void comando(const std::string &s){Serial.entrada=s+"\n";loop();}
void avanzar(uint32_t tiempo){
  for(uint32_t t=0;t<tiempo;t+=1000){
    relojUs+=1000;
    if(relojUs%8000==0) emitirMarcaPrueba();
    loop();
  }
}
void evento(const std::string &s){assert(Serial.salida.find(s)!=std::string::npos);}
int main(int argc,char **argv){
  assert(argc==2);setup();
  assert(ControlPID::leerPeriodoUs()==20000);
  comando("periodo_pid");evento("PID_PERIODO_US,20000");
  for(const char *s:{"periodo0","periodo21","periodo-50","periodo","periodo50x","periodo99999"}){
    Serial.salida.clear();comando(s);evento("PID_PERIODO_RECHAZADO");
    assert(ControlPID::leerPeriodoUs()==20000);
  }
  const int ms=std::stoi(argv[1]);const uint32_t periodo=ms*1000;
  comando("periodo"+std::to_string(ms));assert(ControlPID::leerPeriodoUs()==periodo);
  comando("kp0.002");comando("ki0.001");comando("kd0.0005");comando("r");
  assert(ControlPID::leerPeriodoUs()==periodo);
  comando("tiempo6000");comando("preparar");avanzar(64000);
  Serial.salida.clear();comando("periodo"+std::to_string(ms==20?50:20));
  evento("PID_PERIODO_RECHAZADO");assert(ControlPID::leerPeriodoUs()==periodo);
  Serial.salida.clear();comando("pid");assert(Ensayos::leerEstado()==Ensayos::Estado::Pid);
  evento("PID_PERIODO_US,"+std::to_string(periodo));
  avanzar(1000000);
  const auto r=ControlPID::leer();assert(r.disponible && r.dtUs==periodo && r.omitidos==0);
  assert(std::fabs(r.p-.002f*r.error)<.00001f);
  assert(std::isfinite(r.i) && std::isfinite(r.d));
  const auto estado=Ensayos::leerEstado();const auto u=Freno::leerAccionAplicada();
  comando("periodo"+std::to_string(ms==20?50:20));
  assert(ControlPID::leerPeriodoUs()==periodo && Ensayos::leerEstado()==estado);
  assert(Freno::leerAccionAplicada()==u);
  comando("periodo_pid");
  Serial.salida.clear();comando("cancelar");
  evento("PID_CALCULOS,"+std::to_string(1+1000000/periodo));
  evento("PID_DT_MIN_US,"+std::to_string(periodo));evento("PID_DT_MAX_US,"+std::to_string(periodo));
  evento("PID_OMITIDOS,0");
  assert(ControlPID::leerPeriodoUs()==periodo);
  // Una pausa superior al límite común de 100 ms sigue produciendo fallo temporal.
  comando("preparar");avanzar(64000);comando("pid");avanzar(100000);
  Serial.salida.clear();relojUs+=150000;loop();
  evento("PID_FALLO_TIEMPO");evento("PID_DT_MAX_US,");
  assert(Ensayos::leerEstado()==Ensayos::Estado::Fallo);
  ControlPID::iniciar();assert(ControlPID::leerPeriodoUs()==20000);
  std::cout<<"Periodo "<<ms<<" ms, uso real, ganancias, bloqueo y resumen correctos\n";
}
