// dxm_fldigi – MFSK, THOR und DominoEX für DX Expedition: Sendesignal und Empfang.
//
// Gerechnet wird mit den Betriebsarten aus fldigi (src/mfsk, src/thor, src/dominoex samt Filtern, Viterbi-Dekodierer,
// Verschachtelung und Zeichentabellen) – unverändert. fldigi hängt sie an seine Oberfläche und seine Soundkarte;
// hier ersetzt ein schlankes Gerüst (Ordner geruest) beides: Ton und Zeichen laufen über dieses Programm.
// Bildübertragung und Nebentext gibt es hier nicht.
//
// Senden:   dxm_fldigi tx <Betriebsart> <Mittenfrequenz Hz>
//           Der Text kommt über die Standardeingabe.
//           Ausgabe (Standardausgabe): der Ton, roh, float32, 8000 Hz, ein Kanal.
// Empfang:  dxm_fldigi rx <Betriebsart> <Mittenfrequenz Hz>
//           läuft mit. Eingabe in Rahmen:  int32 n, danach n Abtastwerte int16 (8000 Hz, ein Kanal)
//                                          n = -1: ein int32 folgt – neue Mittenfrequenz in Zehntel-Hz
//                                          n =  0: Ende
//           Ausgabe zeilenweise:           Z <Code>                   ein empfangenes Zeichen
//                                          S <Güte> <Frequenz Hz> <Werte>   Zustand, etwa zweimal je Sekunde und
//                                                                     nach jedem Schub Zeichen; Güte 0…100 wie
//                                                                     die Signalanzeige in fldigi, Frequenz = Mitte
//                                                                     nach dem Nachziehen
// Betriebsarten: MFSK8 MFSK16 MFSK32 MFSK64 · THOR4 THOR8 THOR16 · DOMINOEX4 DOMINOEX8 DOMINOEX16
//                (die mit 8000 Hz Abtastrate; die übrigen Spielarten rechnen mit 11025 Hz)

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <cstdint>
#include <cstdarg>
#include <new>
#include <string>
#include <vector>
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#endif

#include "modem.h"
#include "mfsk.h"
#include "thor.h"
#include "dominoex.h"
#include "fl_digi.h"
#include "configuration.h"
#include "status.h"
#include "main.h"
#include "trx.h"

// ---------------------------------------------------------------- Speicher stets genullt (nichts hängt vom Zufall ab)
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

// ---------------------------------------------------------------- was fldigi sonst bereitstellt
einstellungen_t progdefaults;
zustand_t progStatus;
static status_ton_t ton_ort;
status_ton_t *wf = &ton_ort;
modem *active_modem = 0;
state_t trx_state = STATE_RX;
bool bHistory = false, bHighSpeed = false, rx_only = false;
std::string PicsDir, HomeDir, TempDir, AvatarDir;
bool mailserver = false, mailclient = false, arqmode = false;

double modem::frequency = 1500;
double modem::tx_frequency = 1500;
bool modem::XMLRPC_CPS_TEST = false;

modem::modem() {
	frequency = tx_frequency = wf->Carrier();
	mode = 0;
	stopflag = false;
	fragmentsize = 0;
	samplerate = 8000;
	reverse = false;
	sigsearch = 0;
	sig_start = sig_stop = false;
	bandwidth = 0.0;
	freqerr = 0.0;
	squelch = 0.0;
	metric = 0.0;
	syncpos = 0.0;
	historyON = false;
	scopemode = Digiscope::BLANK;
	s2n_ncount = s2n_sum = s2n_sum2 = s2n_metric = 0.0;
	s2n_valid = false;
	cap = CAP_RX | CAP_TX;
}
void modem::init() { stopflag = false; }
int modem::tx_process() { return 0; }

static bool sendet = false;
static std::string text;
static size_t ort = 0;
static std::vector<int> wartend;

void modem::ModulateXmtr(double *buf, int len) {
	if (!sendet) return;
	std::vector<float> f(len);
	for (int i = 0; i < len; i++) f[i] = (float)buf[i];
	fwrite(f.data(), sizeof(float), len, stdout);
}

void put_rx_char(unsigned int data, int) { wartend.push_back((int)(data & 255)); }
void put_sec_char(char) {}
void put_echo_char(unsigned int, int) {}
int get_tx_char(void) { return ort < text.size() ? (int)(unsigned char)text[ort++] : GET_TX_CHAR_ETX; }
void put_status(const char *, double, int) {}
void put_Status1(const char *, double, int) {}
void put_Status2(const char *, double, int) {}
void put_MODEstatus(const char *, ...) {}
void put_MODEstatus(trx_mode) {}
void set_scope_mode(Digiscope::scope_mode) {}
void set_scope(double *, int, bool) {}
void set_video(double *, int, bool) {}
void set_phase(double, double, bool) {}
void set_zdata(void *, int) {}
void set_AFCind(double) {}
void set_AFCrange(double) {}
void activate_mfsk_image_item(bool) {}
void activate_thor_image_item(bool) {}
void clear_StatusMessages() {}
void MilliSleep(long) {}                  // fldigi wartet damit auf seine Soundkarte – hier gibt es keine

// ---------------------------------------------------------------- Betriebsarten
struct art_t { const char *name; int familie; trx_mode mode; };
static const art_t ARTEN[] = {
	{"MFSK8", 0, MODE_MFSK8}, {"MFSK16", 0, MODE_MFSK16}, {"MFSK32", 0, MODE_MFSK32}, {"MFSK64", 0, MODE_MFSK64},
	{"THOR4", 1, MODE_THOR4}, {"THOR8", 1, MODE_THOR8}, {"THOR16", 1, MODE_THOR16},
	{"DOMINOEX4", 2, MODE_DOMINOEX4}, {"DOMINOEX8", 2, MODE_DOMINOEX8}, {"DOMINOEX16", 2, MODE_DOMINOEX16},
};

static modem *anlegen(const char *name, double mitte) {
	for (size_t i = 0; i < sizeof(ARTEN) / sizeof(ARTEN[0]); i++) {
		if (strcmp(ARTEN[i].name, name)) continue;
		ton_ort.carrier = mitte;
		modem *m = 0;
		if (ARTEN[i].familie == 0) m = new mfsk(ARTEN[i].mode);
		else if (ARTEN[i].familie == 1) m = new thor(ARTEN[i].mode);
		else m = new dominoex(ARTEN[i].mode);
		if (m->get_samplerate() != 8000) { fprintf(stderr, "FEHLER Abtastrate %d\n", m->get_samplerate()); exit(2); }
		active_modem = m;
		m->init();                       // wie fldigi beim Wechsel der Betriebsart
		m->set_freq(mitte);
		return m;
	}
	fprintf(stderr, "FEHLER Betriebsart %s\n", name);
	exit(1);
}

static void binaer() {
#ifdef _WIN32
	_setmode(_fileno(stdin), _O_BINARY);
	_setmode(_fileno(stdout), _O_BINARY);
#endif
}

static int senden(const char *name, double mitte) {
	char c;
	while (fread(&c, 1, 1, stdin) == 1) text += c;
	modem *m = anlegen(name, mitte);
	sendet = true;
	m->tx_init();
	long runden = 0;
	while (m->tx_process() >= 0)
		if (++runden > 2000000) { fprintf(stderr, "FEHLER Sender endet nicht\n"); return 2; }
	fflush(stdout);
	return 0;
}

static bool lesen(void *ziel, size_t n) { return fread(ziel, 1, n, stdin) == n; }

static int empfangen(const char *name, double mitte) {
	modem *m = anlegen(name, mitte);
	m->rx_init();
	std::vector<int16_t> roh;
	double puffer[512];
	long seit = 0;
	double gesamt = 0;
	for (;;) {
		int32_t n;
		if (!lesen(&n, 4) || n == 0) break;
		if (n == -1) {
			int32_t w;
			if (!lesen(&w, 4)) break;
			if (fabs(w / 10.0 - mitte) > 0.05) {
				mitte = w / 10.0;
				ton_ort.carrier = mitte;
				m->set_freq(mitte);
				m->rx_init();
			}
			continue;
		}
		if (n < 0 || n > 1000000) break;
		roh.resize(n);
		if (!lesen(roh.data(), (size_t)n * 2)) break;
		for (int ab = 0; ab < n; ab += 512) {            // in Stücken von 512 Werten, wie fldigi
			int k = n - ab < 512 ? n - ab : 512;
			for (int i = 0; i < k; i++) puffer[i] = roh[ab + i] / 32768.0;
			m->rx_process(puffer, k);
			bool neu = !wartend.empty();
			for (size_t i = 0; i < wartend.size(); i++) printf("Z %d\n", wartend[i]);
			wartend.clear();
			seit += k;
			gesamt += k;
			if (neu || seit >= 4000) {
				printf("S %.1f %.1f %.0f\n", m->get_metric(), modem::frequency, gesamt);
				fflush(stdout);
				seit = 0;
			}
		}
	}
	return 0;
}

int main(int argc, char **argv) {
	binaer();
	if (argc < 4) {
		fprintf(stderr, "Aufruf: dxm_fldigi tx|rx Betriebsart Mittenfrequenz\n");
		return 1;
	}
	if (strcmp(argv[1], "tx") == 0) return senden(argv[2], atof(argv[3]));
	if (strcmp(argv[1], "rx") == 0) return empfangen(argv[2], atof(argv[3]));
	return 1;
}
