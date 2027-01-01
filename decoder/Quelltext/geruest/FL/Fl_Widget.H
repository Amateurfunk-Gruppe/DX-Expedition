// Gerüst für dxm_fldigi: ersetzt die Oberfläche (FLTK) von fldigi durch nichts.
#ifndef GERUEST_FL_WIDGET
#define GERUEST_FL_WIDGET
class Fl_Widget {
public:
	void hide() {}
	void show() {}
	void activate() {}
	void deactivate() {}
	void redraw() {}
	bool visible() { return false; }
	void label(const char *) {}
	void copy_label(const char *) {}
};
#endif
