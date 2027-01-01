/* Für dxm_sfox: was der Fortran-Quelltext von WSJT-X aus C braucht.
   Prüfsumme CRC-14 wie boost::augmented_crc in WSJT-X lib/crc14.cpp (dort mit der Boost-Bibliothek),
   dazu die Prüfhilfen für die Fehlersuche mit mehreren Threads – hier gibt es nur einen: ohne Wirkung. */
#include <stdbool.h>

static unsigned int aug_crc(unsigned char const *data, int length, int bits, unsigned int poly)
{
  unsigned int rem = 0, maske = (1u << bits) - 1u;
  for (int i = 0; i < length; ++i)
    for (int b = 7; b >= 0; --b) {
      unsigned int top = (rem >> (bits - 1)) & 1u;
      rem = ((rem << 1) | ((data[i] >> b) & 1u)) & maske;
      if (top) rem ^= poly;
    }
  return rem;
}

short crc14(unsigned char const *d, int n) { return (short)aug_crc(d, n, 14, 0x2757u); }
bool crc14_check(unsigned char const *d, int n) { return aug_crc(d, n, 14, 0x2757u) == 0; }

void wsjt_tsan_acquire_fftw(void) {}
void wsjt_tsan_release_fftw(void) {}
void wsjt_tsan_acquire_four2a_setup(void) {}
void wsjt_tsan_release_four2a_setup(void) {}
