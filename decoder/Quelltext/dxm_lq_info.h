// DX Expedition: Angaben je Dekodierung (Ergänzung zu lq_lib, siehe lq_ergaenzung.py)
#ifndef DXM_LQ_INFO_H
#define DXM_LQ_INFO_H
#include <vector>
#include "lq/types.h"
#include "lq/message.h"
namespace lq {
struct DxmDecode {
    Message msg;
    float freq_hz;       // Frequenz des untersten Tons
    double start_sec;    // Beginn des ersten Symbols in der Aufnahme
    float snr_db;        // S/N bezogen auf 2500 Hz
    bool osd;            // erst die gründliche Suche (ordered statistics) fand das Codewort
    float osd_distance;  // Abstand des Codeworts von den Empfangswerten (0 … 0,04)
};
std::vector<DxmDecode> dxm_audio_to_messages(const std::vector<float>& audio_samples, float freq_min, float freq_max,
                                             float sample_rate, Protocol proto, int num_threads, bool is_deep);
}
#endif
