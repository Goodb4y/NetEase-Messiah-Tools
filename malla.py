# Reader for Messiah meshes that declare a vertex format (P3F_...). Only the first LOD is read.
import re, struct

def load_mesh(path):
    """Return (vertices, uvs, triangles), or None if the file is not a supported mesh."""
    with open(path, 'rb') as f:
        d = f.read()
    m = re.search(rb'P[34][FH](?:_[A-Z]\d[FHB])*', d[:4096])
    if d[:8] != b'.MESSIAH' or not m:
        return None
    pos = m.start() - 2
    subs, nv, ni = struct.unpack_from('<HII', d, pos - 10)
    streams = []
    for _ in range(8):
        n = struct.unpack_from('<H', d, pos)[0]
        text = d[pos + 2 : pos + 2 + n]
        if not re.fullmatch(rb'None|[A-Z]\d[FHB](_[A-Z]\d[FHB])*', text):
            break
        streams.append(text.decode()); pos += 2 + n
    table = pos + 40                       # bounding data
    start = table + 16 * subs
    wide = 4 if nv > 65535 else 2
    index = struct.unpack_from(f'<{ni}{"I" if wide == 4 else "H"}', d, start)
    base = start + ni * wide

    offset, uv_at, uv_type = 0, None, None
    for part in streams[0].split('_'):
        if part[0] == 'T' and uv_at is None:
            uv_at, uv_type = offset, part[2].lower().replace('h', 'e')
        offset += int(part[1]) * {'F': 4, 'H': 2, 'B': 1}[part[2]]
    stride = offset
    ptype = 'f' if streams[0][2] == 'F' else 'e'
    verts = [struct.unpack_from(f'<3{ptype}', d, base + i * stride) for i in range(nv)]
    uvs = [struct.unpack_from(f'<2{uv_type}', d, base + i * stride + uv_at) for i in range(nv)] if uv_type else []

    tris = []
    for s in range(subs):
        first, count, vfirst, vcount = struct.unpack_from('<4I', d, table + 16 * s)
        part = index[first : first + count]
        add = vfirst if part and max(part) < vcount else 0   # local or global indices
        tris += [tuple(part[i + k] + add for k in range(3)) for i in range(0, len(part) - 2, 3)]
    if not tris or max(map(max, tris)) >= nv:
        raise ValueError('Mesh layout not supported')
    return verts, uvs, tris

def save_obj(path, verts, uvs, tris):
    with open(path, 'w') as f:
        f.writelines('v %f %f %f\n' % v for v in verts)
        f.writelines('vt %f %f\n' % (u, 1 - v) for u, v in uvs)
        for t in tris:
            f.write('f ' + ' '.join(f'{i+1}/{i+1}' if uvs else str(i+1) for i in t) + '\n')
