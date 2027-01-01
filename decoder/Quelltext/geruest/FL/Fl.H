#ifndef GERUEST_FL
#define GERUEST_FL
#include "Fl_Widget.H"
struct Fl {
	static void awake() {}
	template <class A, class B> static void awake(A, B) {}
	static void lock() {}
	static void unlock() {}
	static void flush() {}
};
#endif
