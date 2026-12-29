// dxm_lq – Empfang und Sendesignal für die Betriebsarten LQ8, LQ4, LQ2 und LQ16 in DX Expedition.
//
// Gebaut aus der Referenzbibliothek lq_lib von Luis Quesada HB9IPH (MIT-Lizenz, https://github.com/lquesada/lq_lib)
// und der kleinen Ergänzung in lq_ergaenzung.py (Frequenz, Beginn und Signal-Rausch-Abstand je Dekodierung).
//
// Aufruf:
//   dxm_lq rx   MODE datei.wav [gruendlich 0/1] [FminHz] [FmaxHz] [Kerne] [Rufzeichendatei]
//        je Dekodierung eine Zeile  0|snr|dt|df|0|S|G|Nachricht   (wie dxm_ft8), am Schluss  ENDE
//        S = 1: erst die gründliche Suche fand die Nachricht (selten falsch – das Programm prüft sie nach), sonst 0
//        G = Güte: 1.00, bei S = 1 umso kleiner, je weiter das Codewort von den Empfangswerten liegt
//        Rufzeichendatei: bekannte Rufzeichen (eines je Zeile) – damit werden <Hash>-Angaben aufgelöst
//   dxm_lq tx   MODE "NACHRICHT" f0_Hz ausgabe.f32
//        Ausgabe: SENT <so kommt die Nachricht an>, SAMPLES n; Datei mit float32 bei 48 kHz (Amplitude 1)
//   dxm_lq text MODE "NACHRICHT"
//        nur prüfen: SENT <so käme die Nachricht an>
//   MODE: LQ8 (15 s), LQ4 (7,5 s), LQ2 (3,75 s), LQ16 (30 s)
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>
#include <string_view>
#include <thread>
#include <vector>

#include "lq/lq.h"
#include "lq/easy.h"
#include "lq/transport.h"
#include "dxm_lq_info.h"

static bool modus(const std::string& name, lq::Protocol& p) {
    if (name == "LQ8") { p = lq::Protocol::LQ8; return true; }
    if (name == "LQ4") { p = lq::Protocol::LQ4; return true; }
    if (name == "LQ2") { p = lq::Protocol::LQ2; return true; }
    if (name == "LQ16") { p = lq::Protocol::LQ16; return true; }
    return false;
}

// WAV lesen: 16 Bit, ein Kanal (bei zwei Kanälen der erste); Abtastrate kommt zurück
static bool wav_lesen(const char* pfad, std::vector<float>& ton, float& rate) {
    std::ifstream f(pfad, std::ios::binary);
    if (!f) return false;
    std::vector<unsigned char> d((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    if (d.size() < 44 || std::memcmp(d.data(), "RIFF", 4) != 0 || std::memcmp(d.data() + 8, "WAVE", 4) != 0) return false;
    auto u16 = [&](size_t i) { return static_cast<unsigned>(d[i]) | (static_cast<unsigned>(d[i + 1]) << 8); };
    auto u32 = [&](size_t i) { return static_cast<uint32_t>(u16(i)) | (static_cast<uint32_t>(u16(i + 2)) << 16); };
    size_t pos = 12;
    unsigned kanaele = 1, bits = 16;
    rate = 12000.0f;
    while (pos + 8 <= d.size()) {
        uint32_t n = u32(pos + 4);
        if (std::memcmp(d.data() + pos, "fmt ", 4) == 0 && pos + 24 <= d.size()) {
            kanaele = u16(pos + 10);
            rate = static_cast<float>(u32(pos + 12));
            bits = u16(pos + 22);
        } else if (std::memcmp(d.data() + pos, "data", 4) == 0) {
            if (bits != 16 || kanaele < 1) return false;
            size_t anfang = pos + 8;
            size_t ende = std::min(d.size(), anfang + static_cast<size_t>(n));
            size_t schritt = 2 * static_cast<size_t>(kanaele);
            ton.clear();
            ton.reserve((ende - anfang) / schritt);
            for (size_t i = anfang; i + 1 < ende; i += schritt) {
                int16_t v = static_cast<int16_t>(u16(i));
                ton.push_back(static_cast<float>(v) / 32768.0f);
            }
            return true;
        }
        pos += 8 + static_cast<size_t>(n) + (n & 1u);
    }
    return false;
}

static std::vector<std::string> rufzeichen_lesen(const char* pfad) {
    std::vector<std::string> liste;
    std::ifstream f(pfad);
    std::string z;
    while (std::getline(f, z)) {
        std::string r;
        for (char c : z) {
            if (c == '\r' || c == '\n' || c == ' ' || c == '\t') continue;
            r.push_back(static_cast<char>(std::toupper(static_cast<unsigned char>(c))));
        }
        if (r.size() >= 3 && r.size() <= 16) liste.push_back(r);
        if (liste.size() >= 5000) break;
    }
    return liste;
}

// So kommt eine Nachricht beim Empfänger an: packen, entpacken, als Text – mit den Rufzeichen, die er kennt
static std::string ankunft(const lq::Message& msg, const std::vector<std::string_view>& bekannt) {
    auto nutz = lq::pack(msg);
    if (!nutz) return "";
    auto zur = lq::unpack(*nutz);
    if (!zur) return "";
    lq::Message m = *zur;
    if (!bekannt.empty()) lq::resolve_callsigns(m, bekannt.data(), bekannt.size());
    return lq::format_message(m);
}

int main(int argc, char** argv) {
    if (argc < 4) {
        std::fprintf(stderr, "Aufruf: dxm_lq rx MODE datei.wav [gruendlich] [Fmin] [Fmax] [Kerne] [Rufzeichendatei]\n"
                             "        dxm_lq tx MODE \"NACHRICHT\" f0 ausgabe.f32\n"
                             "        dxm_lq text MODE \"NACHRICHT\"\n");
        return 2;
    }
    const std::string was = argv[1];
    lq::Protocol proto;
    if (!modus(argv[2], proto)) {
        std::printf("FEHLER unbekannte Betriebsart %s\n", argv[2]);
        return 1;
    }
    const auto par = lq::get_protocol_params(proto);

    if (was == "rx") {
        std::vector<float> ton;
        float rate = 12000.0f;
        if (!wav_lesen(argv[3], ton, rate)) {
            std::printf("FEHLER Aufnahme nicht lesbar\n");
            return 1;
        }
        const bool tief = argc > 4 ? std::atoi(argv[4]) != 0 : true;
        const float fmin = argc > 5 ? static_cast<float>(std::atof(argv[5])) : 200.0f;
        const float fmax = argc > 6 ? static_cast<float>(std::atof(argv[6])) : 3000.0f;
        int kerne = argc > 7 ? std::atoi(argv[7]) : 0;
        if (kerne <= 0) {
            kerne = static_cast<int>(std::thread::hardware_concurrency());
            kerne = std::clamp(kerne - 1, 1, 6);          // einen Kern für das Programm selbst lassen
        }
        std::vector<std::string> rufe;
        if (argc > 8) rufe = rufzeichen_lesen(argv[8]);
        std::vector<std::string_view> bekannt(rufe.begin(), rufe.end());
        // Die Bibliothek sucht bis zur oberen Grenze nach dem untersten Ton; das Signal selbst ist par.occupied_bw breit
        auto liste = lq::dxm_audio_to_messages(ton, fmin, fmax - par.occupied_bw, rate, proto, kerne, tief);
        std::sort(liste.begin(), liste.end(), [](const lq::DxmDecode& a, const lq::DxmDecode& b) { return a.freq_hz < b.freq_hz; });
        for (auto& d : liste) {
            if (!bekannt.empty()) lq::resolve_callsigns(d.msg, bekannt.data(), bekannt.size());
            std::string text = lq::format_message(d.msg);
            if (text.empty()) continue;
            // Beginn: wie bei FT8 0,5 s nach Periodenbeginn (bei LQ4/LQ2 der halbe Zwischenraum bis zur Periode)
            const double soll = (proto == lq::Protocol::LQ8 || proto == lq::Protocol::LQ16) ? 0.5 : 0.3;
            const double guete = d.osd ? std::min(0.99, std::max(0.01, 1.0 - static_cast<double>(d.osd_distance) / 0.04)) : 1.0;
            std::printf("0|%.1f|%.2f|%d|0|%d|%.2f|%s\n", static_cast<double>(d.snr_db), d.start_sec - soll,
                        static_cast<int>(std::lround(d.freq_hz)), d.osd ? 1 : 0, guete, text.c_str());
        }
        std::printf("ENDE\n");
        return 0;
    }

    if (was == "tx" || was == "text") {
        lq::Message msg;
        if (!lq::parse_message(argv[3], msg)) {
            std::printf("FEHLER Nachricht nicht lesbar\n");
            return 1;
        }
        std::vector<std::string_view> keine;
        const std::string sent = ankunft(msg, keine);
        if (sent.empty()) {
            std::printf("FEHLER Nachricht passt nicht in das Format\n");
            return 1;
        }
        std::printf("SENT %s\n", sent.c_str());
        if (was == "text") return 0;
        if (argc < 6) {
            std::printf("FEHLER Frequenz und Ausgabedatei fehlen\n");
            return 1;
        }
        const float f0 = static_cast<float>(std::atof(argv[4]));
        lq::ToneSequence seq;
        if (!lq::encode_tones(msg, proto, seq)) {
            std::printf("FEHLER Kodieren fehlgeschlagen\n");
            return 1;
        }
        std::vector<float> welle;
        lq::generate_audio(seq, f0, 48000.0f, welle);
        float spitze = 0.0f;
        for (float v : welle) spitze = std::max(spitze, std::fabs(v));
        if (!(spitze > 0.0f)) {
            std::printf("FEHLER kein Signal erzeugt\n");
            return 1;
        }
        for (float& v : welle) v /= spitze;
        std::ofstream aus(argv[5], std::ios::binary);
        if (!aus) {
            std::printf("FEHLER Ausgabedatei nicht schreibbar\n");
            return 1;
        }
        aus.write(reinterpret_cast<const char*>(welle.data()), static_cast<std::streamsize>(welle.size() * sizeof(float)));
        std::printf("TONES %zu", seq.tones.size());
        for (auto t : seq.tones) std::printf(" %d", static_cast<int>(t));
        std::printf("\nSAMPLES %zu\n", welle.size());
        return 0;
    }

    std::printf("FEHLER unbekannter Aufruf %s\n", was.c_str());
    return 1;
}
