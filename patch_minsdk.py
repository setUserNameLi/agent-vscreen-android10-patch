#!/usr/bin/env python3
"""Patch minSdkVersion in an APK's binary AndroidManifest.xml (in-place, same size)."""
import struct
import sys
import zipfile
import shutil
import os

RES_STRING_POOL_TYPE = 0x0001
RES_XML_TYPE = 0x0003
RES_XML_START_ELEMENT_TYPE = 0x0102
RES_XML_RESOURCE_MAP_TYPE = 0x0180

TYPE_INT_DEC = 0x10
TYPE_INT_HEX = 0x11


def parse_string_pool(data, off):
    # chunk header: type u16, headerSize u16, size u32
    ctype, hsize, csize = struct.unpack_from("<HHI", data, off)
    assert ctype == RES_STRING_POOL_TYPE, hex(ctype)
    string_count, style_count, flags, strings_start, styles_start = struct.unpack_from("<IIIII", data, off + 8)
    utf8 = bool(flags & (1 << 8))
    offs = struct.unpack_from("<%dI" % string_count, data, off + hsize)
    base = off + strings_start
    strings = []
    for o in offs:
        p = base + o
        if utf8:
            # utf16 length (1 or 2 bytes), then utf8 length (1 or 2 bytes)
            n = data[p]
            p += 2 if (n & 0x80) else 1
            n = data[p]
            if n & 0x80:
                n = ((n & 0x7F) << 8) | data[p + 1]
                p += 2
            else:
                p += 1
            strings.append(data[p:p + n].decode("utf-8", "replace"))
        else:
            n = struct.unpack_from("<H", data, p)[0]
            p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, p)[0]
                p += 2
            strings.append(data[p:p + n * 2].decode("utf-16-le", "replace"))
    return strings, hsize, csize


def patch_manifest(xml_bytes, new_min_sdk=None, new_target_sdk=None):
    data = bytearray(xml_bytes)
    ftype, fhsize, fsize = struct.unpack_from("<HHI", data, 0)
    assert ftype == RES_XML_TYPE, hex(ftype)
    off = fhsize
    strings = None
    resmap = None
    while off < fsize:
        ctype, chsize, csize = struct.unpack_from("<HHI", data, off)
        if csize == 0:
            break
        if ctype == RES_STRING_POOL_TYPE:
            strings, _, _ = parse_string_pool(data, off)
        elif ctype == RES_XML_RESOURCE_MAP_TYPE:
            n = (csize - chsize) // 4
            resmap = struct.unpack_from("<%dI" % n, data, off + chsize)
        elif ctype == RES_XML_START_ELEMENT_TYPE:
            line, comment, ns, name = struct.unpack_from("<IIII", data, off + 8)
            attr_start, attr_size, attr_count, id_idx, cls_idx, style_idx = struct.unpack_from("<HHHHHH", data, off + 24)
            el_name = strings[name] if strings else "?"
            attr_off = off + 16 + attr_start
            for i in range(attr_count):
                a = attr_off + i * attr_size
                ans, aname, araw = struct.unpack_from("<III", data, a)
                vsize, res0, dtype, vdata = struct.unpack_from("<HBBI", data, a + 12)
                attr_name = None
                if strings and aname < len(strings):
                    attr_name = strings[aname]
                elif resmap and aname < len(resmap):
                    attr_name = "0x%08x" % resmap[aname]
                if el_name == "uses-sdk" and attr_name in ("minSdkVersion", "targetSdkVersion"):
                    new = None
                    if attr_name == "minSdkVersion" and new_min_sdk is not None:
                        new = new_min_sdk
                    if attr_name == "targetSdkVersion" and new_target_sdk is not None:
                        new = new_target_sdk
                    if new is not None:
                        old = vdata
                        if dtype not in (TYPE_INT_DEC, TYPE_INT_HEX):
                            raise SystemExit("unexpected type %x for %s" % (dtype, attr_name))
                        struct.pack_into("<I", data, a + 16, new)
                        print("patched <%s %s>: %d -> %d (type 0x%x)" % (el_name, attr_name, old, new, dtype))
        off += csize
    return bytes(data)


def rebuild_apk(src, dst, patched_manifest):
    zin = zipfile.ZipFile(src, "r")
    zout = zipfile.ZipFile(dst, "w")
    for info in zin.infolist():
        data = zin.read(info.filename)
        if info.filename == "AndroidManifest.xml":
            data = patched_manifest
        zi = zipfile.ZipInfo(info.filename, date_time=info.date_time)
        zi.compress_type = info.compress_type
        zi.external_attr = info.external_attr
        zi.internal_attr = info.internal_attr
        zout.writestr(zi, data)
    zout.close()
    zin.close()


if __name__ == "__main__":
    src, dst, minsdk = sys.argv[1], sys.argv[2], int(sys.argv[3])
    tgt = int(sys.argv[4]) if len(sys.argv) > 4 else None
    zin = zipfile.ZipFile(src)
    m = zin.read("AndroidManifest.xml")
    zin.close()
    pm = patch_manifest(m, new_min_sdk=minsdk, new_target_sdk=tgt)
    rebuild_apk(src, dst, pm)
    print("wrote", dst)
