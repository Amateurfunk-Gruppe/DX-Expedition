// Gerüst für dxm_fldigi: was die Betriebsarten von fldigis Hauptprogramm rufen. Zeichen und Ton gehen an dxm_fldigi.cpp.
#ifndef GERUEST_FL_DIGI_H
#define GERUEST_FL_DIGI_H
#include <string>
#include <cstddef>
#include "globals.h"
#include "digiscope.h"
#include "FL/Fl.H"
#include "qrunner.h"
#include "debug.h"

#define GET_TX_CHAR_NODATA -1
#define GET_TX_CHAR_ETX 0x03

struct status_ton_t { double Carrier() { return carrier; } double carrier; };
extern status_ton_t *wf;

void put_rx_char(unsigned int data, int style = 0);
void put_sec_char(char chr);
void put_echo_char(unsigned int data, int style = 0);
int get_tx_char(void);
void put_status(const char *msg, double timeout = 0.0, int action = 0);
void put_Status1(const char *msg, double timeout = 0.0, int action = 0);
void put_Status2(const char *msg, double timeout = 0.0, int action = 0);
void put_MODEstatus(const char *fmt, ...);
void put_MODEstatus(trx_mode mode);
void set_scope_mode(Digiscope::scope_mode md);
void set_scope(double *data, int len, bool autoscale = true);
void set_video(double *data, int len, bool dir = true);
void set_phase(double phase, double quality, bool highlight);
void set_zdata(void *zarray, int len);
void set_AFCind(double val);
void set_AFCrange(double val);
void activate_mfsk_image_item(bool b);
void activate_thor_image_item(bool b);
void clear_StatusMessages();
inline void start_deadman() {}
inline void stop_deadman() {}
inline void start_tx() {}

enum { STATUS_CLEAR, STATUS_DIM, STATUS_NUM };
#endif
