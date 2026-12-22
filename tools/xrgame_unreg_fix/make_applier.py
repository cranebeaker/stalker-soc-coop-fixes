"""Make install_xrgame_patch.ps1 (+ .bat): a standalone, Python-free installer for the
xrGame.dll CEntity::Die -> memmove() unregister guard patch.

It contains only the 27-byte delta between the original and patched xrGame.dll, never xrMPE's
binary itself: the patch is applied to the user's own xrGame.dll after verifying its SHA-256,
and can be undone from xrGame.dll.orig.

Usage:
    python make_applier.py <original xrGame.dll> <patched xrGame.dll> <out dir>
"""
import hashlib
import os
import sys


def sha256_upper(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def compute_hunks(orig: bytes, patched: bytes) -> list[tuple[int, bytes]]:
    if len(orig) != len(patched):
        raise ValueError(f"Expected equal lengths, got orig={len(orig)} patched={len(patched)}")
    hunks: list[tuple[int, bytes]] = []
    i = 0
    while i < len(orig):
        if orig[i] != patched[i]:
            j = i
            gap = 0
            while j < len(orig) and (orig[j] != patched[j] or gap < 4):
                gap = 0 if orig[j] != patched[j] else gap + 1
                j += 1
            j -= gap
            hunks.append((i, patched[i:j]))
            i = j + gap
        else:
            i += 1
    # Sanity check: applying hunks reproduces patched bytes identically
    check = bytearray(orig)
    for off, data in hunks:
        check[off:off + len(data)] = data
    if bytes(check) != patched:
        raise AssertionError("Hunk round-trip verification failed")
    return hunks


PS_TEMPLATE = r'''# xrMPE xrGame.dll patch: guards against CEntity::Die -> VCRUNTIME140.dll!memmove() crash.
# Русский: патч xrGame.dll для xrMPE, устраняющий вылет CEntity::Die -> VCRUNTIME140.dll!memmove().
#
# What it does / Что делает: adds a missing `it == vec.end()` check before vector erase in the
# entity unregister routine (xrGame+0x315eb0) called from CEntity::Die. Changes 27 bytes in
# game\bin\xrGame.dll (a backup is kept as xrGame.dll.orig). Required on dedicated server / host.
# Добавляет отсутствующую проверку `it == vec.end()` перед удалением из вектора (xrGame+0x315eb0).
# Меняет 27 байт в game\bin\xrGame.dll (копия оригинала: xrGame.dll.orig).
#
# Usage / Запуск:
#   install_xrgame_patch.bat                  apply the patch / применить патч
#   install_xrgame_patch.bat -Check           show current status / проверить статус
#   install_xrgame_patch.bat -Uninstall       restore the original xrGame.dll / вернуть оригинал
#   install_xrgame_patch.bat -Game "D:\X-Ray Multiplayer Extension\game"
# If the xrMPE launcher updates the game it can restore the original xrGame.dll: run this again.
# Если лаунчер xrMPE обновит игру, он может вернуть оригинальный xrGame.dll: запустите патч снова.
param(
    [string]$Game = "",
    [switch]$Uninstall,
    [switch]$Check
)
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

# The xrGame.dll of xrMPE 0.9 this patch was made for, and the file it produces.
$OrigSha = "@@ORIGSHA@@"
$PatchedSha = "@@PATCHEDSHA@@"
$OrigLen = @@ORIGLEN@@
# Byte changes inside the original file: (offset, new bytes as hex)
$Hunks = @(
@@HUNKS@@
)

function Get-Sha([string]$p) { return (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToUpper() }

function Resolve-Dll([string]$p) {
    if (-not $p) { return $null }
    $p = $p.Trim().Trim('"').Trim()
    if (-not (Test-Path -LiteralPath $p)) { return $null }
    if (Test-Path -LiteralPath $p -PathType Leaf) { return (Resolve-Path -LiteralPath $p).Path }
    foreach ($rel in @("xrGame.dll", "bin\xrGame.dll", "game\bin\xrGame.dll", "X-Ray Multiplayer Extension\game\bin\xrGame.dll")) {
        $c = Join-Path $p $rel
        if (Test-Path -LiteralPath $c -PathType Leaf) { return (Resolve-Path -LiteralPath $c).Path }
    }
    return $null
}

function Find-Dll {
    $Here = Split-Path -Parent $MyInvocation.ScriptName
    $roots = @($Here, (Join-Path $Here ".."))
    foreach ($d in [System.IO.DriveInfo]::GetDrives()) {
        if ($d.DriveType -ne 'Fixed' -or -not $d.IsReady) { continue }
        foreach ($sub in @("", "Games\", "Program Files\", "Program Files (x86)\")) {
            $roots += ($d.RootDirectory.FullName + $sub + "X-Ray Multiplayer Extension")
        }
    }
    foreach ($r in $roots) { $f = Resolve-Dll $r; if ($f) { return $f } }
    Write-Host "xrGame.dll not found automatically. / xrGame.dll не найден автоматически."
    Write-Host "Paste the game folder (the one with bin, addons, patches). / Вставьте путь к папке игры (где лежат bin, addons, patches)."
    $p = Read-Host "Path / Путь"
    $f = Resolve-Dll $p
    if (-not $f) { throw "xrGame.dll not found at: $p / xrGame.dll не найден по пути: $p" }
    return $f
}

if ($Game -eq "") { $dll = Find-Dll }
else {
    $dll = Resolve-Dll $Game
    if (-not $dll) { throw "xrGame.dll not found at: $Game / xrGame.dll не найден по пути: $Game" }
}
$backup = "$dll.orig"
Write-Host "xrGame.dll: $dll"
$sha = Get-Sha $dll

if ($Check) {
    if ($sha -eq $PatchedSha) { Write-Host "PATCHED: the CEntity::Die unregister guard is installed. / ПАТЧ УСТАНОВЛЕН." }
    elseif ($sha -eq $OrigSha) { Write-Host "NOT patched (original xrGame.dll of xrMPE 0.9). / НЕ пропатчен (оригинальный xrGame.dll)." }
    else { Write-Host "Unknown xrGame.dll (SHA-256 $sha). / Неизвестная версия xrGame.dll." }
    return
}

if ($Uninstall) {
    if ($sha -eq $OrigSha) { Write-Host "Already the original xrGame.dll. / Уже оригинальный xrGame.dll."; return }
    if (-not (Test-Path -LiteralPath $backup) -or (Get-Sha $backup) -ne $OrigSha) {
        throw "No valid backup (xrGame.dll.orig) next to xrGame.dll. Let the xrMPE launcher repair the game files. / Нет копии xrGame.dll.orig. Пусть лаунчер xrMPE восстановит файлы игры."
    }
    try { Copy-Item -LiteralPath $backup -Destination $dll -Force }
    catch { throw "Cannot write xrGame.dll. Close the game, the dedicated server and the launcher. / Не удалось записать xrGame.dll. Закройте игру, сервер и лаунчер." }
    Write-Host "Original xrGame.dll restored. / Оригинальный xrGame.dll восстановлен."
    return
}

if ($sha -eq $PatchedSha) { Write-Host "Already patched. Nothing to do. / Уже пропатчено. Ничего делать не нужно."; return }
if ($sha -ne $OrigSha) {
    Write-Host ""
    Write-Host "NOT PATCHED: this xrGame.dll is not the one the patch was made for (xrMPE 0.9, SHA-256 $OrigSha)." -ForegroundColor Red
    Write-Host "Yours has SHA-256 $sha. Update the game with the xrMPE launcher and try again." -ForegroundColor Red
    Write-Host "НЕ ПРОПАТЧЕНО: этот xrGame.dll не тот, для которого сделан патч (xrMPE 0.9, SHA-256 $OrigSha)." -ForegroundColor Red
    Write-Host "У вас SHA-256 $sha. Обновите игру лаунчером xrMPE и повторите." -ForegroundColor Red
    throw "unknown xrGame.dll / неизвестный xrGame.dll"
}

$bytes = [System.IO.File]::ReadAllBytes($dll)
if ($bytes.Length -ne $OrigLen) { throw "unexpected size of xrGame.dll / неожиданный размер xrGame.dll" }
foreach ($h in $Hunks) {
    $hex = [string]$h[1]
    for ($i = 0; $i -lt $hex.Length / 2; $i++) { $bytes[[int]$h[0] + $i] = [Convert]::ToByte($hex.Substring($i * 2, 2), 16) }
}

$tmp = "$dll.new"
[System.IO.File]::WriteAllBytes($tmp, $bytes)
if ((Get-Sha $tmp) -ne $PatchedSha) { Remove-Item -LiteralPath $tmp -Force; throw "internal check failed (patched file differs from expected SHA-256) / внутренняя проверка не прошла" }

if (-not (Test-Path -LiteralPath $backup)) { Copy-Item -LiteralPath $dll -Destination $backup }
try { Copy-Item -LiteralPath $tmp -Destination $dll -Force }
catch {
    Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
    Write-Host "Cannot write xrGame.dll. Close the game, the dedicated server (black window) and the xrMPE launcher, then run again." -ForegroundColor Red
    Write-Host "Не удалось записать xrGame.dll. Закройте игру, выделенный сервер (чёрное окно) и лаунчер xrMPE, затем запустите снова." -ForegroundColor Red
    throw
}
Remove-Item -LiteralPath $tmp -Force
Write-Host ""
Write-Host "Patched. Original kept as xrGame.dll.orig." -ForegroundColor Green
Write-Host "Готово. Оригинал сохранён как xrGame.dll.orig." -ForegroundColor Green
'''


def generate_applier(orig: bytes, patched: bytes, out_dir: str) -> None:
    hunks = compute_hunks(orig, patched)
    hunk_txt = ",\r\n".join(f'    @({off}, "{data.hex()}")' for off, data in hunks)
    ps = (
        PS_TEMPLATE.replace("@@ORIGSHA@@", sha256_upper(orig))
        .replace("@@PATCHEDSHA@@", sha256_upper(patched))
        .replace("@@ORIGLEN@@", str(len(orig)))
        .replace("@@HUNKS@@", hunk_txt)
    )
    assert "\u2014" not in ps
    os.makedirs(out_dir, exist_ok=True)
    ps_path = os.path.join(out_dir, "install_xrgame_patch.ps1")
    with open(ps_path, "wb") as f:
        f.write(b"\xef\xbb\xbf" + ps.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8"))
    bat_path = os.path.join(out_dir, "install_xrgame_patch.bat")
    bat = (
        "@echo off\r\n"
        "rem Applies the CEntity::Die unregister guard patch to xrMPE's xrGame.dll (see install_xrgame_patch.ps1).\r\n"
        'powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_xrgame_patch.ps1" %*\r\n'
        "pause\r\n"
    )
    with open(bat_path, "wb") as f:
        f.write(bat.encode("ascii"))
    total_bytes = sum(len(d) for _, d in hunks)
    print(f"hunks: {len(hunks)}, total bytes: {total_bytes}, orig {sha256_upper(orig)[:16]}, patched {sha256_upper(patched)[:16]}")


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print("usage: python make_applier.py <original xrGame.dll> <patched xrGame.dll> <out dir>", file=sys.stderr)
        return 2
    orig = open(argv[1], "rb").read()
    patched = open(argv[2], "rb").read()
    generate_applier(orig, patched, argv[3])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
