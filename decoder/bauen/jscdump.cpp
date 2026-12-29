// Schreibt das JS8-Wörterbuch (JSC) aus dem JS8Call-Quelltext in eine kompakte Datei – mit allen Feldern, wie sie dort stehen
#include <cstdio>
#include <cstring>
#include <cstdint>
#include "jsc.h"
static void eintrag(FILE* f, const Tuple& t) {
    uint8_t l = (uint8_t)strlen(t.str); uint8_t s = (uint8_t)t.size; uint32_t i = (uint32_t)t.index;
    fwrite(&l, 1, 1, f); fwrite(t.str, 1, l, f); fwrite(&s, 1, 1, f); fwrite(&i, 4, 1, f);
}
int main(int argc, char** argv) {
    FILE* f = fopen(argv[1], "wb");
    uint32_t n = JSC::size, p = JSC::prefixSize;
    int abw_map = 0, abw_list = 0;
    fwrite("JSC2", 1, 4, f); fwrite(&n, 4, 1, f); fwrite(&p, 4, 1, f);
    for (uint32_t i = 0; i < n; i++) {
        if (strlen(JSC::map[i].str) > 255 || JSC::map[i].size > 255 || JSC::map[i].size < 0) { printf("zu lang bei %u\n", i); return 1; }
        if (JSC::map[i].index != (int)i || JSC::map[i].size != (int)strlen(JSC::map[i].str)) abw_map++;
        eintrag(f, JSC::map[i]);
    }
    for (uint32_t i = 0; i < n; i++) {
        if (JSC::list[i].size != (int)strlen(JSC::list[i].str) || strcmp(JSC::list[i].str, JSC::map[JSC::list[i].index].str) != 0) abw_list++;
        eintrag(f, JSC::list[i]);
    }
    for (uint32_t i = 0; i < p; i++) {      // Anzahl kann groesser als 255 sein: ganz schreiben
        uint8_t l = (uint8_t)strlen(JSC::prefix[i].str); uint32_t s = (uint32_t)JSC::prefix[i].size, x = (uint32_t)JSC::prefix[i].index;
        fwrite(&l, 1, 1, f); fwrite(JSC::prefix[i].str, 1, l, f); fwrite(&s, 4, 1, f); fwrite(&x, 4, 1, f);
    }
    fclose(f);
    printf("geschrieben: %u Eintraege, %u Praefixe; Eintraege mit abweichender Laengenangabe: Tabelle %d, Liste %d\n", n, p, abw_map, abw_list);
    return 0;
}
