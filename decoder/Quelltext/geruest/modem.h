// Gerüst für dxm_fldigi: die Grundklasse „modem“ von fldigi, auf das gekürzt, was die Betriebsarten selbst benutzen.
// Ton und Zeichen laufen nicht zu Soundkarte und Fenster, sondern über die Funktionen in fl_digi.h zum Hauptprogramm.
#ifndef GERUEST_MODEM_H
#define GERUEST_MODEM_H
#include <string>
#include <cstring>
#include <cmath>
#include "globals.h"
#include "ascii.h"
#include "filters.h"
#include "digiscope.h"

#define OUTBUFSIZE 65536
#ifndef M_PI
#define M_PI (3.1415926535897932385)
#endif
#define TWOPI (2.0 * M_PI)
#ifndef CLAMP
#define CLAMP(x, low, high) (((x)>(high))?(high):(((x)<(low))?(low):(x)))
#endif

class modem {
public:
	static double frequency;
	static double tx_frequency;
	static bool XMLRPC_CPS_TEST;
protected:
	trx_mode mode;
	bool stopflag;
	int fragmentsize;
	int samplerate;
	bool reverse;
	int sigsearch;
	bool sig_start;
	bool sig_stop;
	double bandwidth;
	double freqerr;
	double squelch;
	double metric;
	double syncpos;
	double outbuf[OUTBUFSIZE];
	bool historyON;
	Digiscope::scope_mode scopemode;
	double s2n_ncount, s2n_sum, s2n_sum2, s2n_metric;
	bool s2n_valid;
	unsigned cap;
public:
	modem();
	virtual ~modem() {}
	virtual void init();
	virtual void tx_init() = 0;
	virtual void rx_init() = 0;
	virtual void restart() = 0;
	virtual void rx_flush() {}
	virtual int tx_process();
	virtual int rx_process(const double *, int len) = 0;
	virtual void shutdown() {}
	virtual void send_color_image(std::string) {}
	virtual void send_Grey_image(std::string) {}
	virtual void thor_send_image(std::string s = "", bool grey = false) {}
	virtual void thor_send_avatar() {}
	virtual void m_thor_send_avatar() {}

	trx_mode get_mode() const { return mode; }
	virtual void set_freq(double f) { frequency = f; tx_frequency = f; freqerr = 0.0; }
	int get_freq() const { return (int)(frequency + 0.5); }
	void set_sigsearch(int n) { sigsearch = n; freqerr = 0.0; }
	double get_txfreq() const { return tx_frequency; }
	double get_txfreq_woffset() const { return tx_frequency; }
	void set_metric(double m) { metric = m; }
	void display_metric(double m) { metric = m; }
	double get_metric() const { return metric; }
	void set_reverse(bool on) { reverse = on; }
	bool get_reverse() const { return reverse; }
	double get_bandwidth() const { return bandwidth; }
	void set_bandwidth(double b) { bandwidth = b; }
	int get_samplerate() const { return samplerate; }
	void set_samplerate(int r) { samplerate = r; }
	void ModulateXmtr(double *, int);
	void videoText() {}
	void set_stopflag(bool b) { stopflag = b; }
	bool get_stopflag() const { return stopflag; }
	int update_quality(int value, int mode = 0) { guete_fec = value; return value; }
	int get_quality(int mode = 0) { return guete_fec; }
	int guete_fec = 0;
	unsigned get_cap(void) const { return cap; }
	enum { CAP_AFC = 1 << 0, CAP_AFC_SR = 1 << 1, CAP_REV = 1 << 2, CAP_IMG = 1 << 3, CAP_BW = 1 << 4, CAP_RX = 1 << 5, CAP_TX = 1 << 6 };
protected:
	virtual void s2nreport(void) {}
};

extern modem *active_modem;
#endif
