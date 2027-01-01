// Bild- und Avatarübertragung (THOR-Bild) gibt es in dxm_fldigi nicht: hier steht nur, was thor.cxx dafür voraussetzt.
#include <FL/Fl_Double_Window.H>
struct thor_auswahl_t { int value() { return 0; } };
static Fl_Double_Window *thorpicTxWin = 0;
static thor_auswahl_t *selthorpicSize = 0;
static Fl_Shared_Image *my_avatar_img = 0;
static unsigned char avatar[59 * 74 * 3];
std::string thor::imageheader;
std::string thor::avatarheader;
int thor::IMAGEspp = THOR_IMAGESPP;
static void thor_clear_avatar() {}
static void thor_showRxViewer(char) {}
static void thor_update_avatar(unsigned char, int) {}
static void thor_updateRxPic(unsigned char, int) {}
static void thor_enableshift() {}
static void thor_clear_tximage() {}
static void thor_updateTxPic(unsigned char, int) {}
static int thorpic_TxGetPixel(int, int) { return 0; }
static int thor_get_avatar_pixel(int, int) { return 0; }
