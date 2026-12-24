# Weapon Damage UI Bar Fix (`weapon_damage_ui`)

## Root Cause

Stock `scripts/ui_wpn_params.script` (from Call of Pripyat `vanilla.db0`) computes the inventory damage bar from weapon `hit_power` alone and ignores ammo `k_hit`:

- `GetDamage()` normalizes `hit_power` against `0..0.9`.
- `GetDamageMP()` (used in multiplayer / coop) multiplies `hit_power * 100` and clamps to `1..100`.

In xrMPE (`xrmpe_configs.db`), most weapons have `hit_power` in `0.89..1.40` while actual per-shot damage scaling lives in ammo `k_hit` (e.g. `5.45x39` `0.33`, `5.56x45` `0.35`, `9x18` `0.62`, `9x39` `0.65`, `7.62x54` `1.00`, `12x76` slug `1.35`, `12x70` buckshot `0.36 x 13` pellets). As a result, almost every rifle, pistol, and sniper rifle pegs the inventory Damage bar at 100%.

## Changes

- `gamedata/scripts/ui_wpn_params.dscript`:
  - Overrides `GetDamage()` and `GetDamageMP()` to compute effective per-shot damage: `hit_power * ammo_k_hit` (with `math.sqrt(buck_shot)` weighting when `buck_shot > 1` so buckshot shotguns scale consistently alongside slug shotguns).
  - Reads the weapon's first `ammo_class` entry, honoring caliber-conversion upgrades in `upgr_sections` as well as `hit_power` upgrades.
  - Normalizes effective damage against `0..1.50` and clamps to `0..100` (`1..100` for `GetDamageMP`).

### Resulting UI Damage Bars (Examples)

| Weapon | `hit_power` | First Ammo `k_hit` | Effective | Old MP UI | New UI |
|---|---|---|---|---|---|
| AK-74 (`5.45x39`) | 1.30 | 0.33 | 0.43 | 100% | ~29% |
| Vintorez (`9x39`) | 1.00 | 0.65 | 0.65 | 100% | ~43% |
| SVD (`7.62x54`) | 1.00 | 1.00 | 1.00 | 100% | ~67% |
| TOZ-34 (`12x70` buck) | 1.10 | 0.36 (13 pellets) | 1.43 | 100% | ~95% |
| Gauss (`ammo_gauss`) | 80.0 | 2.00 | 160.0 | 100% | 100% |

## Tests

- Offline Lua 5.1 unit test: `python patches/weapon_damage_ui/tests/ui_wpn_params_test.py` (requires `lupa`).
- Repo checks: `tools/check_conflicts.py`, `tools/check_lua_escapes.py`, `tools/luabal.py`, `build.py --no-compress --no-budget-check`.
