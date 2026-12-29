/* CRC-12 wie boost::augmented_crc<12, 0xc06> in lib/crc12.cpp */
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
short crc12(unsigned char const *d, int n) { return (short)aug_crc(d, n, 12, 0xc06u); }
bool crc12_check(unsigned char const *d, int n) { return aug_crc(d, n, 12, 0xc06u) == 0; }
