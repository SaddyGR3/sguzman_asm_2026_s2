#include "Arduino.h"
#include "configuracion.h"
#include "control_pid.h"
#include "ensayos.h"
#include "freno.h"
#include "medicion.h"
#include "motor.h"
#include <cassert>
#include <cmath>
#include <iostream>
uint64_t relojUs=100000;
void (*interrupcion)()=nullptr;
std::vector<std::string> gpio;
std::vector<int> posiciones;
Puerto Serial;
Medicion::Lectura lectura{};
namespace Medicion {
Lectura leerLectura(){return lectura;}
void leerConteos(uint32_t &a,uint32_t &r){a=0;r=0;}
}
namespace Registro {
void emitirEvento(const char *tipo,int valor,uint32_t){
  Serial.print(tipo);Serial.print(",");Serial.println(valor);
}
}
void muestra(float rpm,bool valida=true){
  relojUs+=20000;
  lectura.rpm=rpm;lectura.rpmCruda=rpm;lectura.valida=valida;
  lectura.instanteUs=micros();lectura.antiguedadUs=0;
  lectura.estado=valida?Medicion::Estado::Reciente:Medicion::Estado::SinSenal;
  Ensayos::actualizar();ControlPID::actualizar();
}
void iniciar(int duracion=6000){
  Motor::iniciar();Freno::iniciar();Ensayos::iniciar();ControlPID::iniciar();
  Ensayos::configurarDuracion(duracion);Ensayos::preparar();
  lectura.rpm=1300;lectura.valida=true;lectura.pulsosAceptados=7;
  lectura.instanteUs=micros();Ensayos::iniciarPID();
  assert(Ensayos::leerEstado()==Ensayos::Estado::Pid);
}
int main(int argc,char **argv){
  assert(argc==2);std::string caso=argv[1];iniciar();
  if(caso=="rechazo"){
    for(int i=0;i<20;++i)muestra(1300);
    const int angulo=Freno::leerAngulo();
    const float integral=ControlPID::leer().i;
    assert(angulo<45);
    for(float falsa:{1681.f,4194.f,6476.f,1681.f}){
      muestra(falsa);
      assert(!Ensayos::lecturaPidConfiable());
      assert(!ControlPID::leer().disponible);
      assert(Freno::leerAngulo()==angulo);
      assert(Ensayos::leerEstado()==Ensayos::Estado::Pid);
      assert(Serial.salida.find("PID_LECTURA_RECHAZADA_RPM,"+std::to_string(int(falsa)))!=std::string::npos);
    }
    muestra(1300);assert(ControlPID::leer().disponible);
    assert(std::fabs(ControlPID::leer().i-integral)<.00001f);
    muestra(1450);assert(Ensayos::lecturaPidConfiable()); // limite inclusivo
    muestra(1601);assert(!Ensayos::lecturaPidConfiable());
    // Otra corrida no hereda la RPM baja ni los rechazos anteriores.
    Ensayos::cancelar();iniciar();muestra(1300);assert(Ensayos::lecturaPidConfiable());
  }else if(caso=="parada" || caso=="parada_sin_senal"){
    // Referencia <350 RPM antes de los seis segundos; luego 1,5 s sin datos utiles.
    for(int i=0;i<225;++i)muestra(1300);
    muestra(300);const int angulo=Freno::leerAngulo();
    for(int i=0;i<77;++i){
      muestra(caso=="parada"?1681:NAN,caso=="parada");
      if(Ensayos::leerEstado()==Ensayos::Estado::Pid)assert(Freno::leerAngulo()==angulo);
    }
    assert(Ensayos::leerEstado()==Ensayos::Estado::Finalizado);
    assert(Serial.salida.find("ENSAYO_PID_FIN_PARADA")!=std::string::npos);
    assert(!Motor::estaEncendido() && Freno::leerAngulo()==45);
    assert(!ControlPID::leer().disponible);
  }else assert(false);
  std::cout<<caso<<" correcto\n";
}
