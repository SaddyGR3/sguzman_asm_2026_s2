#include "Arduino.h"
#include "control_pid.h"
#include "ensayos.h"
#include "freno.h"
#include <cassert>
#include <iostream>
uint64_t relojUs=0;
void (*interrupcion)()=nullptr;
std::vector<std::string> gpio;
std::vector<int> posiciones;
Puerto Serial;
void setup();void loop();
void orden(const std::string &s){Serial.entrada=s+"\n";loop();}
std::string consulta(){Serial.salida.clear();orden("antibloqueo");return Serial.salida;}
int main(){
 setup();
 const auto inicial=consulta();assert(inicial.find("AB_CFG_MODO,1")!=std::string::npos);
 orden("ab_editar");orden("ab_modo2");orden("ab_exceso80");
 assert(consulta().find("AB_CFG_MODO,1")!=std::string::npos); // El borrador no cambia la configuracion.
 orden("ab_aplicar");auto aplicado=consulta();
 assert(aplicado.find("AB_CFG_MODO,2")!=std::string::npos && aplicado.find("AB_CFG_EXCESO,80")!=std::string::npos);
 orden("ab_editar");orden("ab_ventana50");orden("ab_tolerancia100");orden("ab_aplicar");
 assert(consulta()==aplicado); // Rechazo atomico por combinacion incoherente.
 orden("ab_editar");orden("ab_modo0");orden("ab_excesoX");orden("ab_aplicar");
 assert(consulta()==aplicado);
 orden("ab_editar");orden("ab_modo0");orden("cancelar");orden("ab_aplicar");
 // Cancelar tambien descarta el borrador, conservando los valores confirmados.
 assert(consulta().find("AB_CFG_MODO,2")!=std::string::npos);
 orden("preparar");assert(Ensayos::estaActivo());
 orden("ab_editar");orden("ab_modo0");orden("ab_aplicar");
 assert(consulta().find("AB_CFG_MODO,2")!=std::string::npos);
 assert(Ensayos::estaActivo());orden("cancelar");
 ControlPID::iniciar();assert(consulta().find("AB_CFG_MODO,1")!=std::string::npos);
 std::cout<<"Configuracion AB atomica, consulta, errores, cancelacion y bloqueo activo correctos\n";
}
