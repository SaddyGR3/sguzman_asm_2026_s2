#pragma once
#include "pid.h"
namespace ControlPID {
enum class Ganancia { Kp, Ki, Kd };
struct Ganancias { float kp, ki, kd; };
constexpr float kpMaximo = 0.1f;
constexpr float kiMaximo = 0.1f;
constexpr float kdMaximo = 0.01f;
void iniciar();
Ganancias leerGanancias();
bool configurarGanancia(Ganancia tipo, float valor);
void informarGanancias();
bool configurarModoRegiones(bool habilitado);
bool configurarLimitesRegiones(int umbralRpm, int bandaRpm);
bool configurarGananciaRegion(bool alta, Ganancia tipo, float valor);
void informarRegiones();
bool regionesHabilitadas();
Ganancias leerGananciasRegion(bool alta);
int leerUmbralRpm();
int leerBandaRpm();
uint32_t leerPeriodoUs();
bool configurarPeriodoMs(int periodoMs);
void informarPeriodo();
void informarTemporizacion();
void informarAntibloqueo();
void configurarPerturbacion(int duracionMs, int aumentoPct, int momentoPct = 50);
void iniciarPerturbacionPid(uint32_t duracionEnsayoMs);
void terminarPerturbacion(bool cancelarArmado);
bool editarAntibloqueo();
bool cambiarAntibloqueo(const char *campo, int valor);
bool aplicarAntibloqueo();
void descartarAntibloqueo();
bool listoParaActuar();
void reiniciar();
bool precargarArranque(float accion);
bool anticipacionActiva();
float calcularAccionBase(uint32_t ahoraMs);
void actualizar();
const PID::Resultado &leer();
const char *nombreEstado();
uint32_t leerTiempoCalculoUs();
}
