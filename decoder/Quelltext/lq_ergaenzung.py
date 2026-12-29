# -*- coding: utf-8 -*-
"""Ergänzt die Bibliothek lq_lib (MIT-Lizenz, Luis Quesada HB9IPH) um das, was DX Expedition je Dekodierung braucht:
Frequenz, Beginn, Signal-Rausch-Abstand und die Angabe, ob erst die gründliche Suche das Ergebnis fand. Die Bibliothek selbst bleibt unverändert – geändert wird eine Kopie
von src/transport.cpp (Ausgabe: transport_dxm.cpp).

Aufruf:  python lq_ergaenzung.py <Ordner lq_lib> <Ausgabeordner>
"""
import os
import sys

lib, aus = sys.argv[1], sys.argv[2]
os.makedirs(aus, exist_ok=True)
t = open(os.path.join(lib, "src", "transport.cpp"), encoding="utf-8").read()


def ersetzen(text, alt, neu):
    if text.count(alt) != 1:
        sys.exit("Stelle nicht (genau einmal) gefunden – passt diese Ergänzung noch zur Bibliothek?\n" + alt)
    return text.replace(alt, neu)


# 1. Ergebnis eines Kandidaten: Signal-Rausch-Abstand dazu
t = ersetzen(t, """struct CandidateResult {
    bool ok = false;
    Message msg;
    float freq_hz = 0.0f;
    double start_sample = 0.0;
};""", """struct CandidateResult {
    bool ok = false;
    Message msg;
    float freq_hz = 0.0f;
    double start_sample = 0.0;
    float snr_db = -30.0f;      // DX Expedition: S/N bezogen auf 2500 Hz
    bool osd = false;           // DX Expedition: erst die gründliche Suche (ordered statistics) fand das Codewort
    float osd_distance = 0.0f;  //   … und so weit liegt es von den Empfangswerten weg (0 = deckungsgleich)
};""")

# 1b. Merken, wenn erst die gründliche Suche das Codewort fand – dort entstehen die seltenen Falschdekodierungen
t = ersetzen(t, """                finish_decode(decoded_91, ctx.proto, res.msg)) {
                ok = true;
                break;
            }""", """                finish_decode(decoded_91, ctx.proto, res.msg)) {
                ok = true;
                res.osd = true;
                res.osd_distance = distance;
                break;
            }""")

# 2. Nach erfolgreicher Dekodierung: Leistung auf den gesendeten Tönen gegen die übrigen Töne aller Symbole
t = ersetzen(t, """    if (!ok) return res;
    res.ok = true;
    res.freq_hz = static_cast<float>(f_base - L.center_tone * spacing + best_df);""", """    if (!ok) return res;
    {
        // DX Expedition: S/N aus allen Symbolen – die Töne der dekodierten Nachricht sind jetzt bekannt.
        ToneSequence dxm_seq;
        double dxm_sig = 0.0, dxm_rest = 0.0;
        int dxm_n = 0;
        if (encode_tones(res.msg, ctx.proto, dxm_seq) && static_cast<int>(dxm_seq.tones.size()) == nsym) {
            for (int k = 0; k < nsym; ++k) {
                for (int tt = 0; tt < nt; ++tt) {
                    const double p = std::norm(cs[static_cast<size_t>(k) * nt + tt]);
                    if (tt == dxm_seq.tones[static_cast<size_t>(k)]) dxm_sig += p; else dxm_rest += p;
                }
                ++dxm_n;
            }
        }
        if (dxm_n > 0 && dxm_rest > 0.0) {
            dxm_sig /= dxm_n;
            dxm_rest /= static_cast<double>(dxm_n) * (nt - 1);
            const double baud = 1.0 / ctx.params.symbol_period;
            // Ein starkes Signal liegt mit einem kleinen Anteil auch auf den Nachbartönen (weiche Tonübergänge) –
            // ohne Ausgleich bliebe die Anzeige bei etwa +3 dB stehen. Anteil ausgemessen: 8 Töne 0,00104, 4 Töne 0,00416.
            const double q = dxm_sig / dxm_rest;
            const double leck = (nt == 8) ? 0.00104 : 0.00416;
            const double x = (q - 1.0) / std::max(1.0 - leck * q, 0.02);
            res.snr_db = static_cast<float>(std::min(30.0, 10.0 * std::log10(std::max(x, 1e-3) * baud / 2500.0)));
        }
    }
    res.ok = true;
    res.freq_hz = static_cast<float>(f_base - L.center_tone * spacing + best_df);""")

# 3. Eigene Dekodierfunktion: wie audio_to_messages, aber mit Frequenzbereich und den Angaben je Dekodierung
t = ersetzen(t, """#pragma pack(push, 1)
struct WavHeader {""", """std::vector<DxmDecode> dxm_audio_to_messages(const std::vector<float>& audio_samples, float freq_min, float freq_max,
                                             float sample_rate, Protocol proto, int num_threads, bool is_deep) {
    std::vector<DxmDecode> out;
    std::vector<Message> decoded_messages;
    if (sample_rate <= 0.0f) return out;
    auto params = get_protocol_params(proto);
    size_t samples_per_sym = static_cast<size_t>(std::round(params.symbol_period * sample_rate));
    if (samples_per_sym == 0) return out;
    size_t frame_samples = samples_per_sym * params.total_symbols;
    if (audio_samples.size() < frame_samples) return out;
    double energy = 0.0;
    for (float s : audio_samples) energy += static_cast<double>(s) * s;
    if (!(energy > 1e-5)) return out;

    DecodeContext ctx;
    ctx.proto = proto;
    ctx.params = params;
    ctx.layout = make_frame_layout(proto);
    ctx.sample_rate = sample_rate;
    ctx.deep = is_deep;
    ctx.sym_len = static_cast<int>(samples_per_sym);
    freq_min = std::max(100.0f, freq_min);
    freq_max = std::min(freq_max, sample_rate * 0.5f - params.occupied_bw - 3.0f * params.tone_spacing);
    if (freq_max <= freq_min) return out;
    ctx.spec_fft = next_fast_size(ctx.sym_len * ctx.freq_osr);
    const float bin_hz = sample_rate / static_cast<float>(ctx.spec_fft);
    const float top_hz = std::min(freq_max + params.occupied_bw + 2.0f * params.tone_spacing, sample_rate * 0.5f);
    ctx.spec_bins = std::min(ctx.spec_fft / 2, static_cast<int>(std::ceil(top_hz / bin_hz)) + 1);
    ctx.bin_lo = std::max(1, static_cast<int>(std::floor(freq_min / bin_hz)));
    ctx.bin_hi = std::min(static_cast<int>(std::ceil(freq_max / bin_hz)),
                          ctx.spec_bins - 1 - static_cast<int>(std::ceil(tone_bin_offset(ctx, ctx.layout.num_tones - 1))));
    if (ctx.bin_hi < ctx.bin_lo) return out;

    build_spectrogram(ctx, audio_samples);
    if (ctx.num_steps <= 0) return out;
    build_spectrum(ctx, audio_samples);

    const int max_candidates = is_deep ? DEEP_MAX_CANDIDATES : FAST_MAX_CANDIDATES;
    const float min_score = is_deep ? DEEP_MIN_SCORE : FAST_MIN_SCORE;
    std::vector<Candidate> tried;
    const int passes = is_deep ? 2 : 1;
    for (int pass = 0; pass < passes; ++pass) {
        std::vector<Candidate> cands = find_candidates(ctx, max_candidates, min_score, tried);
        if (cands.empty()) break;
        auto results = decode_candidates(ctx, cands, num_threads);
        tried.insert(tried.end(), cands.begin(), cands.end());
        int new_hits = 0;
        for (const auto& r : results) {
            if (!r.ok) continue;
            if (std::find(decoded_messages.begin(), decoded_messages.end(), r.msg) != decoded_messages.end()) continue;
            decoded_messages.push_back(r.msg);
            out.push_back({r.msg, r.freq_hz, r.start_sample / static_cast<double>(sample_rate), r.snr_db, r.osd, r.osd_distance});
            mask_decoded(ctx, r.msg, r.freq_hz, r.start_sample);
            ++new_hits;
        }
        if (new_hits == 0) break;
    }
    return out;
}

#pragma pack(push, 1)
struct WavHeader {""")

# die Erklärung der eigenen Funktion muss vor der ersten Benutzung bekannt sein
t = ersetzen(t, "\nnamespace lq {\n", '\n#include "dxm_lq_info.h"\n\nnamespace lq {\n')

open(os.path.join(aus, "transport_dxm.cpp"), "w", encoding="utf-8").write(t)
print("geschrieben:", os.path.join(aus, "transport_dxm.cpp"))
