#ifndef GERUEST_FL_SI
#define GERUEST_FL_SI
class Fl_Shared_Image {
public:
	static Fl_Shared_Image *get(const char *, int = 0, int = 0) { return 0; }
	const char *const *data() const { return 0; }
	int d() const { return 0; }
	int w() const { return 0; }
	int h() const { return 0; }
	void release() {}
};
#endif
