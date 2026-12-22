# xrGame.dll patch: guard against `CEntity::Die` -> `VCRUNTIME140.dll!memmove()` crash

Русская версия ниже / Russian version below.

## English

### Problem

On xrMPE 0.9 dedicated servers (and listen-server hosts), entity death can trigger a fatal `ACCESS_VIOLATION` inside `VCRUNTIME140.dll!memmove()+78`:

```text
VCRUNTIME140.dll!memmove() + 78 byte(s)
xrGame.dll + 0x315ed2  (group/squad member unregister routine at xrGame+0x315eb0)
xrGame.dll + 0x285f76  (CEntity::Die)
```

Disassembly of `xrGame.dll` (xrMPE 0.9, SHA-256 `EF430B5F39628DCD03A4DD6E44B114559549660DD06D3F3218296D1EEE1C462E`) at `RVA 0x315eb0`:

```asm
315eb0: 55 8b ec             push ebp ; mov ebp, esp
315eb3: 53 8b 5d 08 56 57    push ebx ; mov ebx, [ebp+8] ; push esi ; push edi
315eb9: 8b f1                mov  esi, ecx
315ebb: 53                   push ebx              ; entity
315ebc: ff 76 10             push [esi+0x10]       ; vec.end()
315ebf: ff 76 0c             push [esi+0x0c]       ; vec.begin()
315ec2: e8 b9 03 26 00       call 0x576280         ; __std_find_trivial_4 (__stdcall) -> eax = it
315ec7: 8b 4e 10             mov  ecx, [esi+0x10]  ; ecx = vec.end()
315eca: 8d 50 04             lea  edx, [eax+4]     ; edx = it + 1
315ecd: 2b ca                sub  ecx, edx         ; ecx = end - (it + 1)  <-- -4 (0xFFFFFFFC) if it == end!
315ecf: 51 52 50             push ecx ; push edx ; push eax
315ed2: e8 d5 0a 26 00       call 0x5769ac         ; memmove(it, it + 1, end - (it + 1)) -> CRASH!
315ed7: 8b 4e 10 83 c4 0c    mov  ecx, [esi+0x10] ; add esp, 0x0c
315edd: 83 c1 fc 89 4e 10    add  ecx, -4 ; mov [esi+0x10], ecx
...
3160a1: 5f 5e 5b 5d c2 04 00 pop edi ; pop esi ; pop ebx ; pop ebp ; ret 4
```

In X-Ray Engine (`CGroupHierarchyHolder::unregister_in_group`), `VERIFY(I != m_members.end())` is stripped in Release builds, so `m_members.erase(I)` executes unconditionally even when the entity was already unregistered. Passing `it == vec.end()` computes a byte length of `-4` (`0xFFFFFFFC`) for `memmove`, immediately crashing the server process.

### How the patch works

No new PE sections are added and the DLL file size (`7,915,520` bytes) is unchanged. Only **27 bytes** across 3 hunks are modified, using position-independent relative jumps (ASLR-safe):

1. **RVA `0x315ec7` (file offset `0x3152c7`, 6 bytes):** replace `mov ecx, [esi+0x10]; lea edx, [eax+4]` with `jmp 0x57b280; nop` (`e9 b4 53 26 00 90`).
2. **RVA `0x57b280` (file offset `0x57a680`, 19 bytes in `.text` zero-padded slack space):**
   ```asm
   57b280: 8b 4e 10             mov  ecx, [esi+0x10]
   57b283: 3b c1                cmp  eax, ecx
   57b285: 0f 84 16 ae d9 ff    je   0x3160a1          ; clean epilogue (if it == end, return)
   57b28b: 8d 50 04             lea  edx, [eax+4]
   57b28e: e9 3a ac d9 ff       jmp  0x315ecd          ; resume original memmove / erase
   ```
3. **PE `.text` header (file offset `0x228`, 2 bytes):** extend `.text` `VirtualSize` from `0x57a274` to `0x57a300` (within `RawSize = 0x57a400`).

A source-level fix in `xray16_xrMPE` is a single line in `CGroupHierarchyHolder::unregister_in_group`:

```cpp
if (I == m_members.end())
    return;
```

### Files

No xrMPE binary is included in this repository. All scripts operate strictly on the user's own `xrGame.dll` after checking its SHA-256.

| File | Description |
|---|---|
| `build_patch.py` | Builds the patched `xrGame.dll` from the original (Python 3 stdlib only, no pip dependencies). |
| `make_applier.py` | Generates standalone `install_xrgame_patch.ps1` and `install_xrgame_patch.bat` containing only the 27-byte delta, with `-Check` and `-Uninstall` support and `xrGame.dll.orig` backup. |
| `test_patch.py` | Offline stdlib-only unit test verifying assembly, branch math, hunk generation, negative guards, and applier generation on a synthetic PE. |

### Usage (developers / server hosts)

```bat
python tools\xrgame_unreg_fix\build_patch.py "C:\X-Ray Multiplayer Extension\game\bin\xrGame.dll" build\xrGame.patched.dll
python tools\xrgame_unreg_fix\make_applier.py "C:\X-Ray Multiplayer Extension\game\bin\xrGame.dll" build\xrGame.patched.dll build\xrgame_applier
```

Then run `build\xrgame_applier\install_xrgame_patch.bat` with the game, dedicated server, and xrMPE launcher closed (`-Check` shows status, `-Uninstall` restores `xrGame.dll.orig`).

> **Note:** Like `tools/xrcore_4gb/`, this modifies an xrMPE engine binary (`game\bin\xrGame.dll`). It is kept separate from gamedata patches and does not ship any binary; obtain xrMPE team approval before bundling an engine patch in an official release.

## Русский

На выделенном сервере / хосте xrMPE 0.9 смерть сущности иногда приводит к вылету `ACCESS_VIOLATION` в `VCRUNTIME140.dll!memmove()+78` из `CEntity::Die` (`xrGame+0x285f76`) -> `xrGame+0x315eb0`. Причина: в Release-сборке `VERIFY(I != m_members.end())` вырезан, и при повторной/отсутствующей отписке `std::find` возвращает `vec.end()`, после чего в `memmove` передаётся длина `-4` (`0xFFFFFFFC`).

Патч меняет 27 байт в `game\bin\xrGame.dll` (не увеличивая размер файла и не добавляя новых секций), вставляя проверку `if (eax == ecx) return;` в нулевом выравнивании секции `.text` (`0x57b280`). Бинарных файлов xrMPE в репозитории нет; `build_patch.py` и `make_applier.py` работают только поверх собственного `xrGame.dll` пользователя с проверкой SHA-256 и резервной копией `xrGame.dll.orig`.
