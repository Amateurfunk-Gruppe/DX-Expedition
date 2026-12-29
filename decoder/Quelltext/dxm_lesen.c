/* Binäres Lesen der Standardeingabe für dxm_jtty: genau n Bytes oder weniger am Ende. */
#include <stdio.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

int dxm_lesen(void *ziel, int n)
{
    static int bereit = 0;
    int da = 0;
    if (!bereit) {
#ifdef _WIN32
        _setmode(_fileno(stdin), _O_BINARY);
#endif
        bereit = 1;
    }
    while (da < n) {
        size_t r = fread((char *)ziel + da, 1, (size_t)(n - da), stdin);
        if (r == 0)
            break;
        da += (int)r;
    }
    return da;
}

/* Prüfhilfen des WSJT-X-Quelltextes für die Fehlersuche mit mehreren Threads. Hier gibt es nur einen: ohne Wirkung. */
void wsjt_tsan_acquire_fftw(void) {}
void wsjt_tsan_release_fftw(void) {}
void wsjt_tsan_acquire_four2a_setup(void) {}
void wsjt_tsan_release_four2a_setup(void) {}
