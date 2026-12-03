#pragma once
#include <stdint.h>

namespace PID {
struct Parametros {
  float kp;
  float ki;
  float kd;
  float tauDerivadaS;
  uint32_t periodoUs;
  uint32_t intervaloMaximoUs;
};
struct Muestra {
  float rpm;
  uint32_t instanteUs;
  bool valida;
};
enum class Estado {
  Inactivo, SinConfigurar, Valido, MedicionInvalida,
  EntradaInvalida, TiempoExcedido, ErrorNumerico
};
struct Resultado {
  float error, p, i, d, solicitada, limitada;
  uint32_t dtUs, omitidos;
  bool disponible, liberacion;
  Estado estado;
};

// No conoce el servo, el sensor, Serial ni el reloj del microcontrolador.
class Controlador {
 public:
  Controlador();
  bool configurar(const Parametros &parametros);
  // Cambia P/I/D sin borrar tiempos, derivada ni integral durante un ensayo.
  bool cambiarGanancias(float kp, float ki, float kd);
  void reiniciar();
  // Pausa sin integrar datos falsos ni perder la integral aprendida.
  void suspenderMedicion();
  bool precargarIntegral(float accion);
  // Ajusta I a la orden aplicada usando P, D y base del ultimo calculo valido.
  // Devuelve validez de la operacion. Los limites pueden impedir coincidencia exacta.
  bool seguirAccion(float accion);
  bool actualizar(float referenciaRpm, const Muestra &muestra, uint32_t ahoraUs,
                  float accionBase = 0, bool anticipado = false, bool integrar = true);
  const Resultado &leer() const;
 private:
  void invalidar(Estado estado);
  Parametros parametros_{};
  Resultado resultado_{};
  bool configurado_ = false, temporizado_ = false, hayMuestra_ = false;
  uint32_t ultimoCalculoUs_ = 0, ultimaMuestraUs_ = 0, omitidos_ = 0;
  float ultimaRpm_ = 0, derivadaFiltrada_ = 0, integral_ = 0;
  float ultimaBase_ = 0;
  bool ultimoAnticipado_ = false, integralExterna_ = false;
};
}
