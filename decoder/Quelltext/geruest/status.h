#ifndef GERUEST_STATUS_H
#define GERUEST_STATUS_H
struct zustand_t {
	double sldrSquelchValue = 0.0;
	bool sqlonoff = false;                 // die Rauschsperre macht DX Expedition selbst
	bool afconoff = true;
	double carrier = 0;
};
extern zustand_t progStatus;
#endif
