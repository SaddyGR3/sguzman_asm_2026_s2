#pragma once
#include <Arduino.h>
#include "configuracion.h"

namespace Ensayos {
enum class Estado {
  Reposo,
  Preparacion,
  DescensoLibre,
  Fijo,
  Pid,
  Finalizado,
  Cancelado,
  Fallo
};

void iniciar();
void configurarPerfil(Configuracion::PerfilVelocidad perfil);
void informarPerfil();
float leerRpmInicio();
float leerRpmCorte();
void preparar();
void prepararAutomatico();
void armarFijoAutomatico(int angulo);
void armarPIDAutomatico();
void iniciarFijo(int angulo);
void iniciarPID();
void fallarControl(const char *motivo);
void configurarDuracion(int duracionMs);
void configurarReferencia(int tipo);
void cancelar();
void actualizar();
// Evaluada en actualizar(), antes de ejecutar ControlPID. No modifica Medicion.
bool lecturaPidConfiable();
void informarEstado();
Estado leerEstado();
const char *nombreEstado();
uint32_t leerTiempoEnsayoMs();
bool estaActivo();
}
