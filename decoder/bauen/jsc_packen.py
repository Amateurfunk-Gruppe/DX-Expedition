# Wandelt die Ausgabe von jscdump in die kompakte Datei decoder/js8_woerter.dat
import lzma, struct, sys
d = open(sys.argv[1], 'rb').read()
assert d[:4] == b'JSC2'
n, p = struct.unpack_from('<II', d, 4)
pos = 12
def lies(k):
    global pos
    out = []
    for _ in range(k):
        l = d[pos]; s = d[pos + 1:pos + 1 + l]; size = d[pos + 1 + l]; idx = struct.unpack_from('<I', d, pos + 2 + l)[0]
        pos += 6 + l
        out.append((s, size, idx))
    return out
m, li = lies(n), lies(n)
pr = []
for _ in range(p):
    l = d[pos]; s = d[pos + 1:pos + 1 + l]; size, idx = struct.unpack_from('<II', d, pos + 1 + l)
    pos += 9 + l
    pr.append((s, size, idx))
assert pos == len(d)
assert sorted(e[2] for e in li) == list(range(n))                      # die Suchliste ist eine Umordnung der Tabelle
assert all(m[e[2]][0] == e[0] for e in li)
teile = [b'JSC3', struct.pack('<II', n, p)]
teile.append(b''.join(bytes([len(e[0])]) + e[0] for e in li))
teile.append(bytes(e[1] for e in li))
teile.append(b''.join(struct.pack('<I', e[2])[:3] for e in li))
ausn = [(i, e[1], e[2]) for i, e in enumerate(m) if e[1] != len(e[0]) or e[2] != i]
teile.append(struct.pack('<I', len(ausn)) + b''.join(struct.pack('<IBI', *a) for a in ausn))
teile.append(b''.join(bytes([len(e[0])]) + e[0] + struct.pack('<II', e[1], e[2]) for e in pr))
roh = b''.join(teile)
open(sys.argv[2], 'wb').write(lzma.compress(roh, preset=9 | lzma.PRESET_EXTREME))
print(len(roh), '->', len(open(sys.argv[2], 'rb').read()), 'Bytes; Praefixe mit Anzahl > 255:', sum(1 for e in pr if e[1] > 255))
