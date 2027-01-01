// Gerüst für dxm_fldigi: die Einstellungen, nach denen die Betriebsarten fragen – mit den Werkseinstellungen von fldigi.
#ifndef GERUEST_CONFIGURATION_H
#define GERUEST_CONFIGURATION_H
#include <string>
struct einstellungen_t {
	bool Pskmails2nreport = false;
	bool StartAtSweetSpot = false;
	double PSKsweetspot = 1000;
	bool slowcpu = false;                  // fldigi ab Werk: true (spart Rechenzeit, liest schlechter) – hier aus
	double THOR_BW = 2.0;
	bool THOR_PREAMBLE = false;
	bool THOR_SOFTSYMBOLS = true;
	bool THOR_SOFTBITS = true;
	bool THOR_FILTER = true;
	double ThorCWI = 0.0;
	std::string THORsecText = "";
	std::string myCall = "";
	bool DOMINOEX_FEC = false;
	double DOMINOEX_BW = 2.0;
	bool DOMINOEX_FILTER = true;
	std::string secText = "";
	bool rsid = false;
	bool changed = false;
};
extern einstellungen_t progdefaults;
#endif
