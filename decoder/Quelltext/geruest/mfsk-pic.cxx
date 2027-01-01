// Bildübertragung (MFSK-Bild) gibt es in dxm_fldigi nicht: hier steht nur, was mfsk.cxx dafür voraussetzt.
Fl_Double_Window *picRxWin = 0, *picTxWin = 0;
picture *picRx = 0, *picTx = 0;
Fl_Button *btnpicTxSendAbort = 0, *btnpicTxSPP = 0;
unsigned char *xmtpicbuff = 0;
int txSPP = 8;
void setpicture_link(mfsk *) {}
void createTxViewer() {}
void createRxViewer() {}
int load_image(const char *) { return 0; }
