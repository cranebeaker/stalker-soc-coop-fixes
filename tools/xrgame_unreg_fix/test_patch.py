"""Offline tests for tools/xrgame_unreg_fix (build_patch.py and make_applier.py).

Runs with Python stdlib only on a synthetic PE image matching the xrMPE 0.9 xrGame.dll .text layout,
without requiring xrGame.dll to be present.

Usage:
    python tools/xrgame_unreg_fix/test_patch.py
"""
import struct
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import build_patch  # noqa: E402
import make_applier  # noqa: E402

fails = 0


def check(name: str, ok: bool, info: str = "") -> None:
    global fails
    print(("PASS " if ok else "FAIL ") + name + (f" : {info}" if info else ""))
    if not ok:
        fails += 1


def make_synthetic_pe() -> bytes:
    """Build a minimal valid PE image with the exact .text section layout of xrMPE 0.9 xrGame.dll."""
    size = build_patch.TEXT_RA + build_patch.TEXT_RSZ
    buf = bytearray(size)
    pe_off = 0x128
    opt_sz = 0xE0
    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, pe_off)
    buf[pe_off:pe_off + 4] = b"PE\x00\x00"
    struct.pack_into("<H", buf, pe_off + 6, 1)       # NumberOfSections
    struct.pack_into("<H", buf, pe_off + 20, opt_sz)  # SizeOfOptionalHeader
    text_hdr = pe_off + 24 + opt_sz
    struct.pack_into(
        "<8sIIII",
        buf,
        text_hdr,
        b".text\x00\x00\x00",
        build_patch.TEXT_VSZ_ORIG,
        build_patch.TEXT_VA,
        build_patch.TEXT_RSZ,
        build_patch.TEXT_RA,
    )
    site_off = build_patch.rva_to_offset(build_patch.SITE_RVA)
    epi_off = build_patch.rva_to_offset(build_patch.EPILOGUE_RVA)
    buf[site_off:site_off + len(build_patch.ORIG_SITE_BYTES)] = build_patch.ORIG_SITE_BYTES
    buf[epi_off:epi_off + len(build_patch.ORIG_EPILOGUE_BYTES)] = build_patch.ORIG_EPILOGUE_BYTES
    return bytes(buf)


def emulate_cave(cave: bytes, *, eax: int, vec_end: int) -> tuple[int, int, int]:
    """Decode and step the exact 19-byte cave machine code, returning (next_rva, ecx, edx)."""
    assert cave[0:3] == bytes.fromhex("8b4e10"), "expected mov ecx, [esi+0x10]"
    ecx = vec_end
    assert cave[3:5] == bytes.fromhex("3bc1"), "expected cmp eax, ecx"
    zf = (eax == ecx)
    assert cave[5:7] == b"\x0f\x84", "expected je rel32"
    je_rel = struct.unpack_from("<i", cave, 7)[0]
    if zf:
        return (build_patch.CAVE_RVA + 11 + je_rel, ecx, 0)
    assert cave[11:14] == bytes.fromhex("8d5004"), "expected lea edx, [eax+4]"
    edx = (eax + 4) & 0xFFFFFFFF
    assert cave[14:15] == b"\xe9", "expected jmp rel32"
    jmp_rel = struct.unpack_from("<i", cave, 15)[0]
    return (build_patch.CAVE_RVA + 19 + jmp_rel, ecx, edx)


# 1. Assemble and step the cave for both it == end and it != end
site, cave = build_patch.assemble_patch()
check("trampoline is 6 bytes (jmp rel32 + nop)", len(site) == 6 and site[0] == 0xE9 and site[5] == 0x90)
check("cave is 19 bytes", len(cave) == 19)

next_hit, ecx_hit, _ = emulate_cave(cave, eax=0x10002000, vec_end=0x10002000)
check("it == vec.end() jumps straight to epilogue (0x3160a1)", next_hit == build_patch.EPILOGUE_RVA and ecx_hit == 0x10002000, hex(next_hit))

next_ok, ecx_ok, edx_ok = emulate_cave(cave, eax=0x10001FF8, vec_end=0x10002000)
check("it != vec.end() computes edx=eax+4 and resumes at 0x315ecd", next_ok == build_patch.RESUME_RVA and ecx_ok == 0x10002000 and edx_ok == 0x10001FFC, hex(next_ok))

# 2. Patch synthetic PE and verify exact hunks + VirtualSize + preservation of untouched bytes
orig_pe = make_synthetic_pe()
patched_pe = build_patch.patch_bytes(orig_pe, check_sha=False)
check("patched PE length unchanged", len(patched_pe) == len(orig_pe))

hunks = make_applier.compute_hunks(orig_pe, patched_pe)
check("exactly 3 byte-delta hunks totaling 27 bytes", len(hunks) == 3 and sum(len(d) for _, d in hunks) == 27, [(hex(o), len(d)) for o, d in hunks])

site_off = build_patch.rva_to_offset(build_patch.SITE_RVA)
cave_off = build_patch.rva_to_offset(build_patch.CAVE_RVA)
check("site trampoline written at expected file offset", patched_pe[site_off:site_off + 6] == site)
check("cave written at expected file offset", patched_pe[cave_off:cave_off + 19] == cave)
check(".text VirtualSize updated to 0x57a300", struct.unpack_from("<I", patched_pe, 0x228)[0] == build_patch.TEXT_VSZ_NEW)

# 3. Negative checks: reject modified site, non-zero cave, and wrong SHA-256
bad_site = bytearray(orig_pe)
bad_site[site_off] ^= 0xFF
try:
    build_patch.patch_bytes(bytes(bad_site), check_sha=False)
    check("rejects mismatched original site bytes", False)
except ValueError:
    check("rejects mismatched original site bytes", True)

bad_cave = bytearray(orig_pe)
bad_cave[cave_off + 10] = 0xCC
try:
    build_patch.patch_bytes(bytes(bad_cave), check_sha=False)
    check("rejects non-zero cave slack space", False)
except ValueError:
    check("rejects non-zero cave slack space", True)

try:
    build_patch.patch_bytes(orig_pe, check_sha=True)
    check("rejects non-matching SHA-256 when check_sha=True", False)
except ValueError:
    check("rejects non-matching SHA-256 when check_sha=True", True)

# 4. make_applier emits valid .ps1 and .bat with expected SHA-256 and hunks
with tempfile.TemporaryDirectory() as td:
    make_applier.generate_applier(orig_pe, patched_pe, td)
    ps_text = (Path(td) / "install_xrgame_patch.ps1").read_text(encoding="utf-8-sig")
    bat_text = (Path(td) / "install_xrgame_patch.bat").read_text(encoding="ascii")
    check("make_applier writes install_xrgame_patch.ps1 with all 3 hunks", "@(552," in ps_text and "@(3232455," in ps_text and "@(5744256," in ps_text)
    check("make_applier writes install_xrgame_patch.bat", "install_xrgame_patch.ps1" in bat_text)

print(f"\nTOTAL FAILS: {fails}")
sys.exit(1 if fails else 0)
