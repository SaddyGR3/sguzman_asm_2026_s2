#include "Arduino.h"
#include "ensayos.h"
#include "motor.h"
#include "freno.h"
#include <cassert>
#include <iostream>
uint64_t relojUs=0;
void (*interrupcion)()=nullptr;
std::vector<std::string> gpio;
std::vector<int> posiciones;
Puerto Serial;
void setup(); void loop();
void comando(const std::string &s){Serial.entrada=s+"\n";loop();}
void marcas(uint32_t periodo){for(int i=0;i<12;++i){relojUs+=periodo;emitirMarcaPrueba();loop();}}
void evento(const std::string &s){assert(Serial.salida.find(s)!=std::string::npos);}
int main(int argc,char **argv){
  assert(argc==2);setup();
  assert(Ensayos::leerRpmInicio()==1300 && Ensayos::leerRpmCorte()==1400);
  comando("perfil");evento("PERFIL_INICIO_RPM,1300");
  const bool bajo=std::string(argv[1])=="1100";
  comando("perfil_1100");evento("PERFIL_INICIO_RPM,1100");
  assert(Ensayos::leerRpmInicio()==1100 && Ensayos::leerRpmCorte()==1200);
  comando("r");assert(Ensayos::leerRpmInicio()==1100);
  if(!bajo){comando("perfil_1300");evento("PERFIL_INICIO_RPM,1300");}
  const float inicio=bajo?1100:1300, corte=inicio+100;
  comando("auto_fijo32");
  evento(bajo?"AUTO_CORTE_OBJETIVO_RPM,1200":"AUTO_CORTE_OBJETIVO_RPM,1400");
  evento(bajo?"AUTO_INICIO_OBJETIVO_RPM,1100":"AUTO_INICIO_OBJETIVO_RPM,1300");
  const auto rechazar=[&](){
    const auto estado=Ensayos::leerEstado(); const int angulo=Freno::leerAngulo();
    const bool motor=Motor::estaEncendido();
    Serial.salida.clear();comando(bajo?"perfil_1300":"perfil_1100");
    evento("PERFIL_CAMBIO_RECHAZADO");assert(Ensayos::leerRpmInicio()==inicio);
    assert(Ensayos::leerEstado()==estado && Freno::leerAngulo()==angulo && Motor::estaEncendido()==motor);
    assert(Serial.salida.find("PERFIL_INICIO_RPM")==std::string::npos);
    comando("perfil");evento(bajo?"PERFIL_INICIO_RPM,1100":"PERFIL_INICIO_RPM,1300");
  };
  assert(Ensayos::leerEstado()==Ensayos::Estado::Preparacion);rechazar();
  // Una vuelta de seis ventanas; primero por debajo del corte, luego por encima.
  marcas(static_cast<uint32_t>(10000000/(corte-50)));
  assert(Ensayos::leerEstado()==Ensayos::Estado::Preparacion);
  marcas(static_cast<uint32_t>(10000000/(corte+50)));
  assert(Ensayos::leerEstado()==Ensayos::Estado::DescensoLibre);rechazar();
  marcas(static_cast<uint32_t>(10000000/(inicio+50)));
  assert(Ensayos::leerEstado()==Ensayos::Estado::DescensoLibre);
  marcas(static_cast<uint32_t>(10000000/(inicio-50)));
  assert(Ensayos::leerEstado()==Ensayos::Estado::Fijo);rechazar();
  comando("cancelar");comando(bajo?"perfil_1300":"perfil_1100");
  assert(Ensayos::leerRpmInicio()==(bajo?1300:1100));
  comando("preparar");marcas(8000);comando("pid");
  assert(Ensayos::leerEstado()==Ensayos::Estado::Pid);
  Serial.salida.clear();comando("perfil_1300");evento("PERFIL_CAMBIO_RECHAZADO");
  assert(Ensayos::leerRpmInicio()==(bajo?1300:1100));
  comando("cancelar");Ensayos::iniciar();assert(Ensayos::leerRpmInicio()==1300);
  std::cout<<"Perfil "<<argv[1]<<", umbrales, consultas y bloqueos correctos\n";
}
