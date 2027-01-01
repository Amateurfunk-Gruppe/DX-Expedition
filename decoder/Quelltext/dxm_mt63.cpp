// dxm_mt63 – MT63 für DX Expedition: Sendesignal und Empfang.
//
// Gerechnet wird mit dem MT63-Kern von Pawel Jalocha (mt63base.cxx, dsp.cxx und die Tabellen daneben), so wie er
// im Quelltext von fldigi liegt (src/mt63, src/include) – unverändert. Dieses Programm stellt ihn nur so ein, wie
// fldigi es in mt63.cxx tut, und reicht Ton und Zeichen durch.
//
// Senden:   dxm_mt63 tx <Bandbreite 500|1000|2000> <lang 0|1> <Mittenfrequenz Hz> [Sekunden Starttöne] [Vorlauf]
//           Der Text kommt über die Standardeingabe. Vorlauf: so viele Füllzeichen (0) gehen dem Text voraus –
//           in dieser Zeit rastet der Empfänger der Gegenstation ein (sonst gehen kurze Sendungen verloren).
//           Ausgabe (Standardausgabe): der Ton, roh, float32, 8000 Hz, ein Kanal (nicht auf 1 gebracht).
// Empfang:  dxm_mt63 rx <Bandbreite> <lang 0|1> <Mittenfrequenz Hz> [lange Mittelung 0|1]
//           läuft mit. Eingabe in Rahmen:  int32 n, danach n Abtastwerte int16 (8000 Hz, ein Kanal)
//                                          n = -1: ein int32 folgt – neue Mittenfrequenz in Zehntel-Hz
//                                          n =  0: Ende
//           Ausgabe zeilenweise:           Z <Code>                          ein empfangenes Zeichen (0…127)
//                                          S <S/N> <Ablage Hz> <Werte> <fest>  Zustand, etwa zweimal je Sekunde
//                                                                            und nach jedem Schub Zeichen;
//                                                                            fest = 1: der Empfänger ist eingerastet
// lang: lange Verschachtelung (64 statt 32 Zeichen) – sicherer bei Störungen, dafür mehr Verzögerung.

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <cstdint>
#include <new>
#include <string>
#include <vector>
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#endif

#include "dsp.h"
#include "mt63base.h"

static const int RATE = 8000;
static const double TONE_AMP = 0.8;                  // wie in fldigi

static void binaer() {
#ifdef _WIN32
	_setmode(_fileno(stdin), _O_BINARY);
	_setmode(_fileno(stdout), _O_BINARY);
#endif
}

static void schreiben(const double *x, int n) {
	std::vector<float> f(n);
	for (int i = 0; i < n; i++) f[i] = (float)x[i];
	fwrite(f.data(), sizeof(float), n, stdout);
}

static void ausgeben(MT63tx &Tx) { schreiben(Tx.Comb.Output.Data, Tx.Comb.Output.Len); }

// Der Kern verlässt sich an zwei Stellen auf Dinge, die fldigi ihm nebenbei liefert:
// – Er benutzt Speicher, den er sich holt, ehe er ihn beschrieben hat (Filtergedächtnis des Empfängers, FFT-Größe).
//   Deshalb gibt dieses Programm jeden Speicher genullt heraus – so hängt nichts vom Zufall ab.
// – Seine Voreinstellung liest die FFT-Größe, bevor sie gesetzt ist. fldigi stellt vor jedem Senden und Empfangen
//   ein zweites Mal vor; genau so hier.
static void *genullt(std::size_t n) {
	void *platz = calloc(1, n ? n : 1);
	if (!platz) { fprintf(stderr, "FEHLER Speicher\n"); exit(2); }
	return platz;
}
void *operator new(std::size_t n) { return genullt(n); }
void *operator new[](std::size_t n) { return genullt(n); }
void operator delete(void *p) noexcept { free(p); }
void operator delete[](void *p) noexcept { free(p); }
void operator delete(void *p, std::size_t) noexcept { free(p); }
void operator delete[](void *p, std::size_t) noexcept { free(p); }

static int senden(int breite, int lang, double mitte, double tonsekunden, int vorlauf) {
	std::string text;
	char c;
	while (fread(&c, 1, 1, stdin) == 1) text += c;

	MT63tx &Tx = *new MT63tx;
	if (Tx.Preset(mitte, breite, lang ? 1 : 0) || Tx.Preset(mitte, breite, lang ? 1 : 0)) { fprintf(stderr, "FEHLER Sender\n"); return 2; }

	// Starttöne an den Rändern des Signals (unterster und oberster Träger), wie fldigi sie sendet
	int bloecke = (int)(RATE * tonsekunden / 512);
	double w1 = 2.0 * M_PI * (mitte - breite / 2.0) / RATE, w2 = 2.0 * M_PI * (mitte + 31.0 * breite / 64.0) / RATE;
	double phi1 = 0.0, phi2 = 0.0, puffer[512];
	for (int i = 0; i < bloecke; i++) {
		for (int j = 0; j < 512; j++) {
			puffer[j] = TONE_AMP * 0.5 * cos(phi1) + TONE_AMP * 0.5 * cos(phi2);
			phi1 += w1; phi2 += w2;
			if (i == 0) puffer[j] *= (1.0 - exp(-1.0 * j / 40.0));
			if (i == bloecke - 1) puffer[j] *= (1.0 - exp(-1.0 * (511 - j) / 40.0));
		}
		schreiben(puffer, 512);
	}
	for (int i = 0; i < Tx.DataInterleave; i++) Tx.SendChar(0);      // Verschachtelung füllen (wie fldigi: ohne Ausgabe)

	for (int i = 0; i < vorlauf; i++) { Tx.SendChar(0); ausgeben(Tx); }   // Vorlauf: Füllzeichen, der Empfänger rastet ein

	for (size_t k = 0; k < text.size(); k++) {
		unsigned char z = (unsigned char)text[k];
		if (z > 127) { Tx.SendChar(127); ausgeben(Tx); z &= 127; }    // 8-Bit-Zeichen wie fldigi
		Tx.SendChar((char)z);
		ausgeben(Tx);
	}
	int rest = Tx.DataInterleave;                                    // Verschachtelung leeren
	while (--rest) { Tx.SendChar(0); ausgeben(Tx); }
	Tx.SendJam();
	ausgeben(Tx);
	fflush(stdout);
	return 0;
}

static bool lesen(void *ziel, size_t n) { return fread(ziel, 1, n, stdin) == n; }

static int empfangen(int breite, int lang, double mitte, int lange_mittelung) {
	MT63rx &Rx = *new MT63rx;
	dspLevelMonitor &Pegel = *new dspLevelMonitor;
	double_buff ein;
	int integ = lange_mittelung ? 32 : 16;
	if (Rx.Preset(mitte, breite, lang ? 1 : 0, integ) || Rx.Preset(mitte, breite, lang ? 1 : 0, integ)) { fprintf(stderr, "FEHLER Empfaenger\n"); return 2; }
	Pegel.Preset(64.0, 0.75);

	std::vector<int16_t> roh;
	long seit = 0;
	double gesamt = 0;
	for (;;) {
		int32_t n;
		if (!lesen(&n, 4) || n == 0) break;
		if (n == -1) {
			int32_t w;
			if (!lesen(&w, 4)) break;
			double neu = w / 10.0;
			if (fabs(neu - mitte) > 0.05) {
				mitte = neu;
				Rx.Preset(mitte, breite, lang ? 1 : 0, integ);
			}
			continue;
		}
		if (n < 0 || n > 1000000) break;
		roh.resize(n);
		if (!lesen(roh.data(), (size_t)n * 2)) break;
		// in Stücken von 512 Werten, wie fldigi den Empfänger füttert
		for (int ab = 0; ab < n; ab += 512) {
			int m = n - ab < 512 ? n - ab : 512;
			if (ein.EnsureSpace(m) == -1) return 2;
			for (int i = 0; i < m; i++) ein.Data[i] = roh[ab + i] / 32768.0;
			ein.Len = m;
			Pegel.Process(&ein);
			Rx.Process(&ein);
			bool neu = false;
			for (int i = 0; i < Rx.Output.Len; i++) { printf("Z %d\n", (int)(unsigned char)Rx.Output.Data[i]); neu = true; }
			seit += m;
			gesamt += m;
			if (neu || seit >= RATE / 2) {
				printf("S %.2f %.1f %.0f %d\n", Rx.FEC_SNR(), Rx.TotalFreqOffset(), gesamt, Rx.SYNC_LockStatus());
				fflush(stdout);
				seit = 0;
			}
		}
	}
	return 0;
}

int main(int argc, char **argv) {
	binaer();
	if (argc < 5) {
		fprintf(stderr, "Aufruf: dxm_mt63 tx|rx Bandbreite lang Mittenfrequenz [Sekunden Starttoene [Vorlauf] | lange Mittelung]\n");
		return 1;
	}
	int breite = atoi(argv[2]), lang = atoi(argv[3]);
	double mitte = atof(argv[4]);
	if (breite != 500 && breite != 1000 && breite != 2000) { fprintf(stderr, "FEHLER Bandbreite (500, 1000, 2000)\n"); return 1; }
	if (strcmp(argv[1], "tx") == 0) return senden(breite, lang, mitte, argc > 5 ? atof(argv[5]) : 2.0, argc > 6 ? atoi(argv[6]) : 0);
	if (strcmp(argv[1], "rx") == 0) return empfangen(breite, lang, mitte, argc > 5 ? atoi(argv[5]) : 0);
	return 1;
}
