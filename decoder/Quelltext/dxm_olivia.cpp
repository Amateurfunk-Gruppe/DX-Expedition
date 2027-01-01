// dxm_olivia – Olivia und Contestia für DX Expedition: Sendesignal und Empfang.
//
// Gerechnet wird mit der Bibliothek von Pawel Jalocha (pj_mfsk.h und die Dateien daneben), so wie sie im
// Quelltext von fldigi liegt (src/include/jalocha) – unverändert. Dieses Programm stellt sie nur so ein,
// wie fldigi es in olivia.cxx und contestia.cxx tut, und reicht Ton und Zeichen durch.
//
// Senden:   dxm_olivia tx <olivia|contestia> <Töne> <Bandbreite> <Mittenfrequenz Hz> [Starttöne 1|0]
//           Der Text kommt über die Standardeingabe.
//           Ausgabe (Standardausgabe): der Ton, roh, float32, 8000 Hz, ein Kanal, Amplitude bis 1.
// Empfang:  dxm_olivia rx <olivia|contestia> <Töne> <Bandbreite> <Mittenfrequenz Hz> <Schwelle>
//           läuft mit. Eingabe in Rahmen:  int32 n, danach n Abtastwerte int16 (8000 Hz, ein Kanal)
//                                          n = -1: zwei int32 folgen – Mittenfrequenz und Schwelle, je in Zehnteln
//                                          n =  0: Ende
//           Ausgabe zeilenweise:           Z <Code>                       ein empfangenes Zeichen (0…255)
//                                          S <S/N> <Ablage Hz> <Werte>    Zustand, etwa zweimal je Sekunde und nach
//                                                                         jedem Schub Zeichen; Werte = bisher
//                                                                         verarbeitete Abtastwerte
// Schwelle: Verhältnis Signal zu Rauschen, ab dem der Empfänger Zeichen ausgibt (fldigi: 3 + Regler/5; 0 = alles).

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <cstdint>
#include <string>
#include <vector>
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#endif

#include "pj_mfsk.h"

static const int RATE = 8000;
static const int BLOCK = 512;                       // wie SCBLOCKSIZE in fldigi
static const int TONDAUER = BLOCK * 16;             // Start- und Endtöne: 8192 Werte
static const int VIERTEL = TONDAUER / 4;

static void binaer() {
#ifdef _WIN32
	_setmode(_fileno(stdin), _O_BINARY);
	_setmode(_fileno(stdout), _O_BINARY);
#endif
}

// Unterster Ton als Vielfaches von 500 Hz – Olivia und Contestia rechnen in fldigi verschieden.
static float erster_ton(bool contestia, size_t toene, size_t breite, double mitte) {
	if (contestia)
		return (float)((mitte - (double)(breite / 2)) / 500.0);
	int ab = (int)((double)breite * (1.0 - 0.5 / (double)toene) / 2.0);
	return (float)((mitte - ab) / 500.0);
}

static void schreiben(const double *x, int n) {
	std::vector<float> f(n);
	for (int i = 0; i < n; i++) f[i] = (float)x[i];
	fwrite(f.data(), sizeof(float), n, stdout);
}

// Zwei Töne an den Rändern des Signals, je zweimal (wie send_tones in fldigi).
static void toene_senden(double mitte, double breite) {
	static double form[VIERTEL];
	static double puffer[TONDAUER];
	for (int i = 0; i < VIERTEL; i++) form[i] = 1.0;
	for (int i = 0; i < VIERTEL / 8; i++)
		form[i] = form[VIERTEL - 1 - i] = 0.5 * (1.0 - cos(M_PI * i / (VIERTEL / 8)));
	double fa = mitte - breite / 2.0, fb = mitte + breite / 2.0, phase = 0.0;
	for (int i = 0; i < VIERTEL; i++) {
		phase += 2.0 * M_PI * fa / RATE; if (phase > M_PI) phase -= 2.0 * M_PI;
		puffer[2 * VIERTEL + i] = puffer[i] = cos(phase) * form[i];
	}
	phase = 0.0;
	for (int i = 0; i < VIERTEL; i++) {
		phase += 2.0 * M_PI * fb / RATE; if (phase > M_PI) phase -= 2.0 * M_PI;
		puffer[3 * VIERTEL + i] = puffer[VIERTEL + i] = cos(phase) * form[i];
	}
	schreiben(puffer, TONDAUER);
}

static int senden(bool contestia, size_t toene, size_t breite, double mitte, bool starttoene) {
	std::string text;
	char c;
	while (fread(&c, 1, 1, stdin) == 1) text += c;

	MFSK_Transmitter<double> Tx;
	Tx.bContestia = contestia;
	Tx.Tones = toene;
	Tx.Bandwidth = breite;
	Tx.SampleRate = RATE;
	Tx.OutputSampleRate = RATE;
	Tx.FirstCarrierMultiplier = erster_ton(contestia, toene, breite, mitte);
	Tx.Reverse = 0;
	if (Tx.Preset() < 0) { fprintf(stderr, "FEHLER Sender\n"); return 2; }
	std::vector<double> puffer(Tx.MaxOutputLen);
	Tx.Start();

	if (starttoene) toene_senden(mitte, (double)breite);
	Tx.PutChar(0);                                   // der Sender braucht mindestens ein Zeichen
	size_t ort = 0;
	bool schluss = false, nachgesendet = false;
	for (;;) {
		if (schluss || Tx.GetReadReady() < Tx.BitsPerSymbol) {
			if (!schluss && ort >= text.size()) schluss = true;
			if (schluss) Tx.Stop();
			else {
				unsigned char z = (unsigned char)text[ort++];
				if (z > 127) { Tx.PutChar(127); Tx.PutChar(z & 127); }   // 8-Bit-Zeichen wie fldigi
				else Tx.PutChar(z);
			}
		}
		int n = Tx.Output(puffer.data());
		if (n > 0) schreiben(puffer.data(), n);
		if (schluss && Tx.DoPostambleYet() == 1 && !nachgesendet) {
			nachgesendet = true;
			if (starttoene) toene_senden(mitte, (double)breite);
			std::vector<double> still(BLOCK, 0.0);
			schreiben(still.data(), BLOCK);
		}
		if (!Tx.Running()) break;
	}
	fflush(stdout);
	return 0;
}

static bool lesen(void *ziel, size_t n) { return fread(ziel, 1, n, stdin) == n; }

static int empfangen(bool contestia, size_t toene, size_t breite, double mitte, double schwelle) {
	MFSK_Receiver<double> Rx;
	Rx.bContestia = contestia;
	Rx.Tones = toene;
	Rx.Bandwidth = breite;
	Rx.SyncMargin = 8;
	Rx.SyncIntegLen = 4;
	Rx.SyncThreshold = schwelle;
	Rx.SampleRate = RATE;
	Rx.InputSampleRate = RATE;
	Rx.FirstCarrierMultiplier = erster_ton(contestia, toene, breite, mitte);
	Rx.Reverse = 0;
	if (Rx.Preset() < 0) { fprintf(stderr, "FEHLER Empfaenger\n"); return 2; }

	std::vector<int16_t> roh;
	std::vector<double> ton;
	long seit = 0;
	long long gesamt = 0;
	for (;;) {
		int32_t n;
		if (!lesen(&n, 4) || n == 0) break;
		if (n == -1) {
			int32_t w[2];
			if (!lesen(w, 8)) break;
			double neu = w[0] / 10.0;
			Rx.SyncThreshold = w[1] / 10.0;
			if (fabs(neu - mitte) > 0.05) {
				mitte = neu;
				Rx.FirstCarrierMultiplier = erster_ton(contestia, toene, breite, mitte);
				Rx.Preset();
			}
			continue;
		}
		if (n < 0 || n > 1000000) break;
		roh.resize(n); ton.resize(n);
		if (!lesen(roh.data(), (size_t)n * 2)) break;
		for (int i = 0; i < n; i++) ton[i] = roh[i] / 32768.0;
		Rx.Process(ton.data(), (size_t)n);
		uint8_t z;
		bool neu = false;
		while (Rx.GetChar(z) > 0) { printf("Z %d\n", (int)z); neu = true; }
		seit += n;
		gesamt += n;
		if (neu || seit >= RATE / 2) {
			printf("S %.2f %.1f %.0f\n", (double)Rx.SignalToNoiseRatio(), (double)Rx.FrequencyOffset(), (double)gesamt);
			fflush(stdout);
			seit = 0;
		}
	}
	return 0;
}

int main(int argc, char **argv) {
	binaer();
	if (argc < 6) {
		fprintf(stderr, "Aufruf: dxm_olivia tx|rx olivia|contestia Toene Bandbreite Mittenfrequenz [Starttoene|Schwelle]\n");
		return 1;
	}
	bool contestia = strcmp(argv[2], "contestia") == 0;
	size_t toene = (size_t)atoi(argv[3]), breite = (size_t)atoi(argv[4]);
	double mitte = atof(argv[5]);
	if (toene < 2 || toene > 256 || (toene & (toene - 1)) || (breite != 125 && breite != 250 && breite != 500 && breite != 1000 && breite != 2000)) {
		fprintf(stderr, "FEHLER Toene (2…256, Zweierpotenz) oder Bandbreite (125…2000)\n");
		return 1;
	}
	if (strcmp(argv[1], "tx") == 0) return senden(contestia, toene, breite, mitte, argc < 7 || atoi(argv[6]) != 0);
	if (strcmp(argv[1], "rx") == 0) return empfangen(contestia, toene, breite, mitte, argc > 6 ? atof(argv[6]) : 3.0);
	return 1;
}
