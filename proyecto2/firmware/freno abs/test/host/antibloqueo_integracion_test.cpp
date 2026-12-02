#include "Arduino.h"
#include "control_pid.h"
#include "ensayos.h"
#include "freno.h"
#include "configuracion.h"
#include <cassert>
#include <cstring>
#include <cmath>
#include <iostream>
uint64_t relojUs=0;
void (*interrupcion)()=nullptr;
std::vector<std::string> gpio;
std::vector<int> posiciones;
Puerto Serial;
void setup();void loop();
uint64_t huella=1469598103934665603ULL;
uint64_t siguiente=8000;
void mezclar(float valor){uint32_t bits;std::memcpy(&bits,&valor,4);huella=(huella^bits)*1099511628211ULL;}
void avanzar(uint32_t us,uint32_t periodo){
 for(uint32_t t=0;t<us;t+=1000){
  relojUs+=1000;
  if(relojUs>=siguiente){emitirMarcaPrueba();siguiente=relojUs+periodo;}
  loop();const auto &r=ControlPID::leer();
  mezclar(Freno::leerAccionAplicada());mezclar(r.i);mezclar(r.p);mezclar(r.d);
 }
}
void comando(const std::string &s){Serial.entrada=s+"\n";loop();}
int main(int argc,char **argv){
 assert(argc==2 || argc==3);setup();comando("periodo"+std::string(argv[1]));
 comando("kp0.00001");comando("ki0.001");comando("kd0");
 comando("preparar");avanzar(64000,8000);comando("pid");
 assert(Ensayos::leerEstado()==Ensayos::Estado::Pid);
 avanzar(220000,8000);
 bool detectado=false, regreso=false;
 uint64_t inicioLiberacion=0;
 float integralPrevia=0;
 for(int paso=0;paso<1200;++paso){
   avanzar(1000,16000);
   const bool activo=Serial.salida.find("AB_LIBERACION_INICIO")!=std::string::npos;
   if(activo && !detectado){
     detectado=true;inicioLiberacion=relojUs;
     const std::string etiqueta="AB_I_PAUSA_X1000000,";
     const auto pos=Serial.salida.find(etiqueta);
     assert(pos!=std::string::npos);
     integralPrevia=std::stoi(Serial.salida.substr(pos+etiqueta.size()))/1000000.0f;
     assert(Freno::leerAccionAplicada()==0);
     if(argc==3 && std::string(argv[2])=="cancelar_liberacion"){
       comando("cancelar");
       assert(Ensayos::leerEstado()==Ensayos::Estado::Cancelado);
       avanzar(400000,16000);
       assert(Ensayos::leerEstado()==Ensayos::Estado::Cancelado);
       assert(Freno::leerAngulo()==Configuracion::anguloLiberado);
       assert(Serial.salida.find("AB_RETORNO_INICIO")==std::string::npos);
       return 0;
     }
   }
   if(detectado && relojUs-inicioLiberacion<Configuracion::antibloqueoLiberacionUs){
     assert(Freno::leerAccionAplicada()==0);
     assert(!ControlPID::leer().disponible);
   }
   if(detectado && !regreso && Serial.salida.find("AB_RETORNO_INICIO")!=std::string::npos){
     regreso=true;
     assert(relojUs-inicioLiberacion>=Configuracion::antibloqueoLiberacionUs);
     assert(ControlPID::leer().disponible && ControlPID::leer().dtUs==0);
     // La integral se reajusta al retorno para cancelar base, P y D acumulados.
     assert(std::fabs(ControlPID::leer().limitada-Freno::leerAccionAplicada())<1e-6f);
     assert(Serial.salida.find("AB_I_SEGUIMIENTO_X1000000")!=std::string::npos);
     assert(std::fabs(ControlPID::leer().i-integralPrevia)>.001f);
     assert(Freno::leerAccionAplicada()==0);
   }
 }
 assert(detectado==(Configuracion::antibloqueoActuacionHabilitada && Configuracion::antibloqueoObservadorHabilitado));
 assert(regreso==(Configuracion::antibloqueoActuacionHabilitada && Configuracion::antibloqueoObservadorHabilitado));
 assert(Ensayos::leerEstado()==Ensayos::Estado::Pid);
 const bool detecto=Serial.salida.find("AB_OBS_DETECCION")!=std::string::npos;
 assert(detecto==Configuracion::antibloqueoObservadorHabilitado);
 if(detecto){
  assert(Serial.salida.find("AB_OBS_PREVIA_X100")!=std::string::npos);
  assert(Serial.salida.find("AB_OBS_INTERVALO_US")!=std::string::npos);
 }
 comando("cancelar");assert(Ensayos::leerEstado()==Ensayos::Estado::Cancelado);
 if(argc==3) std::cout<<Serial.salida;
 else std::cout<<"HUELLA "<<huella<<" "<<posiciones.size()<<"\n";
}
