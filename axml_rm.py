#!/usr/bin/env python3
"""Remove an element (by android:name attribute) from a binary AndroidManifest.xml.

Usage: axml_rm.py <in.apk> <out.apk> --name <element android:name value>
Only handles elements whose removal keeps the XML well-formed (removes element
and its whole subtree, adjusts sizes of ancestor chunks and the root header).
"""
import struct
import sys
import zipfile

CHUNK_STRING_POOL = 0x0001
CHUNK_XML = 0x0003
CHUNK_START_NS = 0x0100
CHUNK_END_NS = 0x0101
CHUNK_START_ELEMENT = 0x0102
CHUNK_END_ELEMENT = 0x0103
CHUNK_RES_MAP = 0x0180


def parse_string_pool(data, off):
    ctype, hsize, csize = struct.unpack_from("<HHI", data, off)
    n, sc, flags, strings_start, styles_start = struct.unpack_from("<IIIII", data, off + 8)
    utf8 = bool(flags & (1 << 8))
    offs = struct.unpack_from("<%dI" % n, data, off + hsize)
    base = off + strings_start
    out = []
    for o in offs:
        p = base + o
        if utf8:
            ln = data[p]
            p += 2 if (ln & 0x80) else 1
            ln = data[p]
            if ln & 0x80:
                ln = ((ln & 0x7F) << 8) | data[p + 1]
                p += 2
            else:
                p += 1
            out.append(data[p:p + ln].decode("utf-8", "replace"))
        else:
            ln = struct.unpack_from("<H", data, p)[0]
            p += 2
            if ln & 0x8000:
                ln = ((ln & 0x7FFF) << 16) | struct.unpack_from("<H", data, p)[0]
                p += 2
            out.append(data[p:p + ln * 2].decode("utf-16-le", "replace"))
    return out


def get_attr(data, chunk_off, strings, attr_name):
    attr_start, attr_size, attr_count = struct.unpack_from("<HHH", data, chunk_off + 24)
    aoff = chunk_off + 16 + attr_start
    for i in range(attr_count):
        a = aoff + i * attr_size
        ns, name, raw = struct.unpack_from("<III", data, a)
        if name < len(strings) and strings[name] == attr_name:
            # raw string index preferred
            if raw != 0xFFFFFFFF and raw < len(strings):
                return strings[raw]
            dtype = data[a + 15]
            vdata = struct.unpack_from("<I", data, a + 16)[0]
            if dtype == 0x03 and vdata < len(strings):
                return strings[vdata]
    return None


def main():
    apk_in, apk_out, target = sys.argv[1], sys.argv[2], sys.argv[4]
    zin = zipfile.ZipFile(apk_in)
    xml = zin.read("AndroidManifest.xml")
    infos = zin.infolist()
    files = {i.filename: zin.read(i.filename) for i in infos}
    zin.close()

    data = bytearray(xml)
    ftype, fhsize, fsize = struct.unpack_from("<HHI", data, 0)
    assert ftype == CHUNK_XML
    off = fhsize
    strings = None
    chunks = []  # (start, end, type, name_or_None)
    while off < fsize:
        ctype, chsize, csize = struct.unpack_from("<HHI", data, off)
        if csize == 0:
            break
        name = None
        if ctype == CHUNK_STRING_POOL:
            strings = parse_string_pool(data, off)
        elif ctype in (CHUNK_START_ELEMENT, CHUNK_END_ELEMENT):
            nm_idx = struct.unpack_from("<I", data, off + 20 if ctype == CHUNK_START_ELEMENT else off + 12)[0]
            name = strings[nm_idx] if strings and nm_idx < len(strings) else None
        chunks.append((off, csize, ctype, name))
        off += csize

    # find target start element and its matching end
    target_start = None
    for i, (o, sz, t, n) in enumerate(chunks):
        if t == CHUNK_START_ELEMENT:
            v = get_attr(data, o, strings, "name")
            if v == target:
                target_start = i
                break
    if target_start is None:
        raise SystemExit("element with android:name=%r not found" % target)
    depth = 0
    end_idx = None
    for j in range(target_start, len(chunks)):
        t = chunks[j][2]
        if t == CHUNK_START_ELEMENT:
            depth += 1
        elif t == CHUNK_END_ELEMENT:
            depth -= 1
            if depth == 0:
                end_idx = j
                break
    assert end_idx is not None
    start_off = chunks[target_start][0]
    end_off = chunks[end_idx][0] + chunks[end_idx][1]
    removed = end_off - start_off

    # ancestor start-element chunks whose size includes this subtree
    ancestors = []
    depth = 0
    for k in range(0, target_start):
        t = chunks[k][2]
        if t == CHUNK_START_ELEMENT:
            depth += 1
            ancestors.append(k)
        elif t == CHUNK_END_ELEMENT:
            depth -= 1
            ancestors.pop()

    # In AXML, a start-element chunk's size covers only that element itself
    # (children follow as sibling chunks), so only the root XML header size
    # needs to shrink.
    print("removing %r subtree: %d bytes, depth=%d" % (target, removed, len(ancestors)))
    struct.pack_into("<I", data, 4, fsize - removed)

    new_xml = bytes(data[:start_off]) + bytes(data[end_off:])
    # sanity: chunk walk
    off = fhsize
    total = struct.unpack_from("<I", new_xml, 4)[0]
    assert total == len(new_xml), (total, len(new_xml))
    cur = 0
    while off < total:
        ctype, chsize, csize = struct.unpack_from("<HHI", new_xml, off)
        assert csize > 0
        off += csize
        cur += 1
    assert off == total

    zout = zipfile.ZipFile(apk_out, "w")
    for info in infos:
        d = new_xml if info.filename == "AndroidManifest.xml" else files[info.filename]
        zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
        zi.compress_type = info.compress_type
        zi.external_attr = info.external_attr
        zi.internal_attr = info.internal_attr
        zout.writestr(zi, d)
    zout.close()
    print("wrote", apk_out)


if __name__ == "__main__":
    main()
