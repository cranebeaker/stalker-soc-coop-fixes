# Door client-sync and nil-zone guard (`door_sync`)

Addresses GitHub Issue #3 ("Sidorovich's bunker door is locked shut on arrival after leaving Dark valley") and client-side door desynchronization across all levels.

## Root causes

1. **All 76 doors in `all.spawn` are `physic_object`, not `physic_door`** (checked directly against `patches/darkvalley_restore/gamedata/spawns/all.spawn`: 76 `physic_object` door entities, 0 `physic_door` entities).
   - Stock `se_item.script:276` (`self.door = section == "physic_door"`) and `bind_physic_object.script:86` (`if self.object:section() == "physic_door"`) only serialize and populate `db.storage[id].door_opened` for `physic_door`.
   - As a result, `db.storage[id].door_opened` is always `nil` on every client for every door in Shadow of COOP (`esc_trader_door`, `yan_door_trader_*`, `x18_codedoor_*`, `sar_codedoor_*`, etc.).
   - In `ph_door.script:86-97`, `action_door:reset_scheme()` on `OnClient()` checks `if db.storage[id].door_opened then self:open_door(true) else self:close_door(true) end` when `self.just_connected` is true. Because `door_opened` is `nil`, the client calls `close_door(true)` and fixes the door physics bone (`ph_element:fix()`), welding already-open doors shut.
   - Furthermore, when a client later transitions locally into a `closed = false` section (e.g., walking into `esc_sr_no_weapon_space_restrictor` after arriving at Cordon from Dark Valley while the server already had `esc_trader_door` in `ph_door@open`), `reset_scheme()` on the client did not call `open_door()`, and because `ph_door@open` has no `on_use`, the door remained permanently welded shut on the client.
2. **Missing `zone == nil` guard in `utils.any_player_in_zone`** (`xrmpe_configs.db/scripts/utils.script:633`).
   - `utils.all_players_in_zone`, `utils.player_in_zone`, and `utils.npc_in_zone` all guard `if zone == nil then return false end`, but `any_player_in_zone` directly calls `zone:inside(v:position())`.
   - When a door (`esc_trader_door` using `on_actor_in_zone = esc_sr_no_weapon_space_restrictor | ph_door@open`) comes online before its target `space_restrictor` is registered in `db.zone_by_name` (for example while walking 550 m from the Dark Valley arrival point `start_actor_02` toward the rookie village), `any_player_in_zone` raises a nil-index error on `zone`.

## Changes

- `gamedata/scripts/ph_door.dscript`:
  - Wraps `action_door:reset_scheme(loading)` without altering `se_item.script` `STATE_Read`/`STATE_Write` (so all existing `.scop` saves remain 100% compatible).
  - On `OnClient()` with `self.just_connected == true` and `db.storage[id].door_opened == nil`, initializes `door_opened = (self.st.closed == false)`.
  - On `OnClient()` when `not was_just_connected`, `self.initialized`, `self.st.closed == false`, and `not self:is_open()`, calls `self:open_door(true)` silently so clients never remain welded shut in an open logic section (and no duplicate open sound is played if `GE_DOOR_CHANGES_STATE` also arrives).
  - Leaves `OnServer()` and `physic_door` objects with explicit `door_opened` values untouched.
- `gamedata/scripts/utils.dscript`:
  - Wraps `any_player_in_zone(npc, zone)` to return `false` when `zone == nil` or `db.mp_actors == nil`.

## Tests

- Offline Lua 5.1 VM test: `python patches\door_sync\tests\door_sync_mock_test.py` (requires `lupa`).
  - Covers `ph_door.dscript` on `physic_object` doors (`door_opened == nil` -> respects `closed = false` on connect, respects `closed = true`, opens silently on section transition to `ph_door@open`), preserves explicit `door_opened` boolean for `physic_door`, and leaves server behavior untouched.
  - Covers `utils.dscript` with `zone == nil`, `db.mp_actors == nil`, and players inside/outside a zone.
- Static repo checks: `tools\check_conflicts.py`, `tools\check_lua_escapes.py`, `tools\luabal.py`, and `build.py --no-compress --no-budget-check`.

## Limits

- Tested offline in Lua 5.1 mock VM, not yet re-verified in a live 2-client harness run from Dark Valley south gate.
