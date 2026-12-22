"""Build a patched xrMPE 0.9 xrGame.dll that guards against CEntity::Die -> memmove() crashes.

Root cause:
    CEntity::Die (xrGame+0x285f76) calls the group/squad unregister routine at xrGame+0x315eb0
    (equivalent to CGroupHierarchyHolder::unregister_in_group). That routine searches an internal
    std::vector<CEntity*> via __std_find_trivial_4 (xrGame+0x576280) and erases the returned
    iterator without checking `it != vec.end()` (in Release builds VERIFY(I != end) is compiled out).
    When an entity is already absent from the vector, `it == end`, so `end - (it + 1) == -4`
    (0xFFFFFFFC) is passed to memmove(end, end + 4, 0xFFFFFFFC) -> ACCESS_VIOLATION in
    VCRUNTIME140.dll!memmove().

Fix (27 bytes changed, 0 bytes added, ASLR-safe relative jumps):
    - Replace 6 bytes at RVA 0x315ec7 (`mov ecx, [esi+0x10]; lea edx, [eax+4]`) with a trampoline
      to unused zero-padded .text slack space at RVA 0x57b280 (`jmp 0x57b280; nop`).
    - Place a 19-byte guard cave at RVA 0x57b280:
          mov ecx, [esi+0x10]
          cmp eax, ecx
          je  0x3160a1          ; clean function epilogue (pop edi; pop esi; pop ebx; pop ebp; ret 4)
          lea edx, [eax+4]
          jmp 0x315ecd          ; resume original sub ecx, edx / memmove path
    - Extend .text VirtualSize from 0x57a274 to 0x57a300 (still well inside RawSize 0x57a400).

Usage (stdlib only, no pip packages required):
    python build_patch.py <original xrGame.dll> <patched xrGame.dll>
"""
import hashlib
import struct
import sys
from pathlib import Path

ORIG_SHA256 = "EF430B5F39628DCD03A4DD6E44B114559549660DD06D3F3218296D1EEE1C462E"
PATCHED_SHA256 = "0B055E1D47B9C46FB2DB70BDAE8D51175321391EFA9D32840BFE362F13E51B8D"
ORIG_SIZE = 7915520

TEXT_VA = 0x1000
TEXT_RA = 0x400
TEXT_VSZ_ORIG = 0x57A274
TEXT_VSZ_NEW = 0x57A300
TEXT_RSZ = 0x57A400

SITE_RVA = 0x315EC7
RESUME_RVA = 0x315ECD
EPILOGUE_RVA = 0x3160A1
CAVE_RVA = 0x57B280

ORIG_SITE_BYTES = bytes.fromhex("8b4e108d5004")          # mov ecx, [esi+0x10]; lea edx, [eax+4]
ORIG_EPILOGUE_BYTES = bytes.fromhex("5f5e5b5dc20400")    # pop edi; pop esi; pop ebx; pop ebp; ret 4


def rva_to_offset(rva: int, text_va: int = TEXT_VA, text_ra: int = TEXT_RA) -> int:
    return text_ra + (rva - text_va)


def assemble_patch() -> tuple[bytes, bytes]:
    """Return (site_trampoline_6b, cave_code_19b) and verify all branch target math."""
    cave = bytearray()
    cave += bytes.fromhex("8b4e10")                          # mov ecx, [esi+0x10]
    cave += bytes.fromhex("3bc1")                            # cmp eax, ecx
    je_rel = EPILOGUE_RVA - (CAVE_RVA + len(cave) + 6)
    cave += b"\x0f\x84" + struct.pack("<i", je_rel)          # je 0x3160a1
    cave += bytes.fromhex("8d5004")                          # lea edx, [eax+4]
    jmp_back_rel = RESUME_RVA - (CAVE_RVA + len(cave) + 5)
    cave += b"\xe9" + struct.pack("<i", jmp_back_rel)        # jmp 0x315ecd
    assert len(cave) == 19

    jmp_cave_rel = CAVE_RVA - (SITE_RVA + 5)
    site = b"\xe9" + struct.pack("<i", jmp_cave_rel) + b"\x90"  # jmp 0x57b280; nop
    assert len(site) == 6

    # Round-trip branch target verification
    assert SITE_RVA + 5 + struct.unpack_from("<i", site, 1)[0] == CAVE_RVA
    assert CAVE_RVA + 5 + 6 + struct.unpack_from("<i", cave, 7)[0] == EPILOGUE_RVA
    assert CAVE_RVA + 14 + 5 + struct.unpack_from("<i", cave, 15)[0] == RESUME_RVA
    return site, bytes(cave)


def patch_bytes(data: bytes, *, check_sha: bool = True) -> bytes:
    """Validate and patch raw xrGame.dll bytes, returning the patched image."""
    raw = bytearray(data)
    if check_sha:
        sha_in = hashlib.sha256(raw).hexdigest().upper()
        if sha_in != ORIG_SHA256:
            raise ValueError(f"Unexpected xrGame.dll SHA-256: {sha_in} (expected {ORIG_SHA256})")
        if len(raw) != ORIG_SIZE:
            raise ValueError(f"Unexpected xrGame.dll size: {len(raw)} (expected {ORIG_SIZE})")

    if len(raw) < 0x40 or raw[:2] != b"MZ":
        raise ValueError("Not a valid PE file (missing MZ signature)")
    pe_off = struct.unpack_from("<I", raw, 0x3C)[0]
    if raw[pe_off:pe_off + 4] != b"PE\x00\x00":
        raise ValueError("Not a valid PE file (missing PE signature)")
    opt_sz = struct.unpack_from("<H", raw, pe_off + 20)[0]
    text_hdr = pe_off + 24 + opt_sz
    name, vsz, va, rsz, ra = struct.unpack_from("<8sIIII", raw, text_hdr)
    if (name.rstrip(b"\x00"), va, ra, vsz, rsz) != (b".text", TEXT_VA, TEXT_RA, TEXT_VSZ_ORIG, TEXT_RSZ):
        raise ValueError(
            f"Unexpected .text section: name={name!r} va={va:#x} ra={ra:#x} vsz={vsz:#x} rsz={rsz:#x}"
        )

    site_off = rva_to_offset(SITE_RVA, va, ra)
    epilogue_off = rva_to_offset(EPILOGUE_RVA, va, ra)
    cave_off = rva_to_offset(CAVE_RVA, va, ra)

    if bytes(raw[site_off:site_off + 6]) != ORIG_SITE_BYTES:
        raise ValueError(f"Site bytes mismatch at RVA {SITE_RVA:#x}: {raw[site_off:site_off + 6].hex(' ')}")
    if bytes(raw[epilogue_off:epilogue_off + 7]) != ORIG_EPILOGUE_BYTES:
        raise ValueError(
            f"Epilogue bytes mismatch at RVA {EPILOGUE_RVA:#x}: {raw[epilogue_off:epilogue_off + 7].hex(' ')}"
        )
    if bytes(raw[cave_off:cave_off + 32]) != b"\x00" * 32:
        raise ValueError(f"Expected zero slack space at RVA {CAVE_RVA:#x}")

    site, cave = assemble_patch()
    raw[site_off:site_off + len(site)] = site
    raw[cave_off:cave_off + len(cave)] = cave
    struct.pack_into("<I", raw, text_hdr + 8, TEXT_VSZ_NEW)

    out = bytes(raw)
    if check_sha:
        sha_out = hashlib.sha256(out).hexdigest().upper()
        if sha_out != PATCHED_SHA256:
            raise ValueError(f"Patched SHA-256 mismatch: {sha_out} (expected {PATCHED_SHA256})")
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: python build_patch.py <original xrGame.dll> <patched xrGame.dll>", file=sys.stderr)
        return 2
    src = Path(argv[1])
    dst = Path(argv[2])
    out = patch_bytes(src.read_bytes(), check_sha=True)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(out)
    site, cave = assemble_patch()
    print(f"Patched {dst} ({len(out)} bytes)")
    print(f"  orig    SHA-256: {ORIG_SHA256}")
    print(f"  patched SHA-256: {hashlib.sha256(out).hexdigest().upper()}")
    print(f"  .text VirtualSize: {TEXT_VSZ_ORIG:#x} -> {TEXT_VSZ_NEW:#x}")
    print(f"  site RVA {SITE_RVA:#x} (6B):  {site.hex(' ')}  ; jmp {CAVE_RVA:#x}; nop")
    print(f"  cave RVA {CAVE_RVA:#x} (19B): {cave.hex(' ')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
