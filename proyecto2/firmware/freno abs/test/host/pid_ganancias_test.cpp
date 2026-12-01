#include "Arduino.h"
#include "configuracion.h"
#include "control_pid.h"
#include "ensayos.h"
#include "freno.h"
#include <cassert>
#include <cmath>
#include <iostream>
uint64_t relojUs=0;
void (*interrupcion)()=nullptr;
std::vector<std::string> gpio;
std::vector<int> posiciones;
Puerto Serial;
void setup();void loop();
void comando(const std::string &s){Serial.entrada=s+"\n";loop();}
void marca(uint32_t periodo=8000){relojUs+=periodo;emitirMarcaPrueba();loop();}
void iguales(ControlPID::Ganancias a,ControlPID::Ganancias b){
  assert(a.kp==b.kp && a.ki==b.ki && a.kd==b.kd);
}
void evento(const std::string &s){assert(Serial.salida.find(s)!=std::string::npos);}
int main(int argc,char **argv){
  assert(argc==2);std::string caso=argv[1];setup();
  const auto defecto=ControlPID::leerGanancias();
  iguales(defecto,{Configuracion::pidKp,Configuracion::pidKi,Configuracion::pidKd});
  if(caso=="valores"){
    comando("kp0.1");comando("ki0.1");comando("kd0.01");
    iguales(ControlPID::leerGanancias(),{.1f,.1f,.01f});
    evento("PID_KP_X1000000,100000");evento("PID_KI_X1000000,100000");evento("PID_KD_X1000000,10000");
    comando("kp0");comando("ki0");comando("kd0");assert(!ControlPID::listoParaActuar());
    comando("kd5e-4");assert(ControlPID::listoParaActuar());
    comando("r");iguales(ControlPID::leerGanancias(),{0,0,.0005f}); // r no reinicia la placa.
    Serial.salida.clear();comando("ganancias");
    evento("PID_KP_X1000000,0");evento("PID_KI_X1000000,0");evento("PID_KD_X1000000,500");
    comando("kd0");
    comando("preparar");for(int i=0;i<7;++i)marca();comando("fijo32");
    for(int i=0;i<5;++i)marca();
    assert(std::string(ControlPID::nombreEstado())=="GANANCIAS_CERO");
    comando("cancelar");ControlPID::iniciar();iguales(ControlPID::leerGanancias(),defecto);
  }else if(caso=="invalidos"){
    for(const char *s:{"kp-0.1","ki-1","kd-0.001","kp0.100001","ki0.100001","kd0.010001",
        "kpnan","kinan","kdinf","kp-inf","ki1e30","kd1e999","kp1e-999","kp","kiabc","kd0.001x"}){
      Serial.salida.clear();comando(s);evento("PID_GANANCIA_RECHAZADA");
      iguales(ControlPID::leerGanancias(),defecto);
      assert(Serial.salida.find("_X1000000")==std::string::npos);
    }
  }else if(caso=="uso"){
    comando("kp0.002");comando("ki0.001");comando("kd0.0005");
    comando("tiempo6000");comando("preparar");for(int i=0;i<7;++i)marca();
    Serial.salida.clear();comando("pid");assert(Ensayos::leerEstado()==Ensayos::Estado::Pid);
    evento("PID_KP_X1000000,2000");evento("PID_KI_X1000000,1000");evento("PID_KD_X1000000,500");
    for(int i=0;i<10;++i)marca();
    assert(ControlPID::leer().disponible);
    assert(std::fabs(ControlPID::leer().p-.002f*ControlPID::leer().error)<.00001f);
    assert(std::fabs(ControlPID::leer().i)>0);
    for(int i=0;i<8;++i)marca(10000);
    assert(ControlPID::leer().disponible && ControlPID::leer().d<0); // D activo sobre la medicion.
    comando("cancelar");
    iguales(ControlPID::leerGanancias(),{.002f,.001f,.0005f});
    comando("preparar");for(int i=0;i<7;++i)marca();comando("pid");
    assert(Ensayos::leerEstado()==Ensayos::Estado::Pid);evento("PID_KD_X1000000,500");
  }else{
    comando(caso=="descenso"?"auto_preparar":"preparar");
    if(caso=="descenso"){
      for(int i=0;i<7;++i)marca(7000);
      assert(Ensayos::leerEstado()==Ensayos::Estado::DescensoLibre);
    }else if(caso=="fijo" || caso=="pid"){
      for(int i=0;i<7;++i)marca();
      comando(caso=="fijo"?"fijo32":"pid");
      assert(Ensayos::leerEstado()==(caso=="fijo"?Ensayos::Estado::Fijo:Ensayos::Estado::Pid));
    }else assert(caso=="preparacion" && Ensayos::leerEstado()==Ensayos::Estado::Preparacion);
    Serial.salida.clear();comando("kp0.02");comando("ki0.01");comando("kd0.0005");
    iguales(ControlPID::leerGanancias(),defecto);
    evento("PID_GANANCIA_RECHAZADA,0");evento("PID_GANANCIA_RECHAZADA,1");evento("PID_GANANCIA_RECHAZADA,2");
    assert(Serial.salida.find("_X1000000")==std::string::npos);
    comando("ganancias");evento("PID_KP_X1000000,5000");evento("PID_KI_X1000000,4000");evento("PID_KD_X1000000,0");
  }
  std::cout<<"Ganancias PID "<<caso<<" correcto\n";
}
