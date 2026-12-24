"""Offline Lua 5.1 unit test for coop_balance.trader_ammo stock preservation and wiped-save recovery."""
from pathlib import Path
import lupa.lua51 as lupa

SCRIPT = Path(__file__).resolve().parents[1] / "gamedata" / "scripts" / "coop_balance.script"


def main() -> None:
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(
        """
_now = 10000
function time_global() return _now end
function OnServer() return true end
function IsDedicatedServer() return false end
function get_players_count() return 2 end
function printf_msg() end
function getFS() return nil end
function ini_file() return nil end

db = {
    mp_actors = {
        [1] = { alive = function() return true end },
        [2] = { alive = function() return true end },
    }
}

created = {}
function alife()
    return {
        create = function(_, item, pos, lvid, gvid, parent_id)
            table.insert(created, { item = item, parent_id = parent_id })
        end
    }
end

local function make_ini(sections)
    return {
        section_exist = function(_, s) return sections[s] ~= nil end,
        line_count = function(_, s) return sections[s] and #sections[s] or 0 end,
        r_line = function(_, s, idx)
            local row = sections[s] and sections[s][idx + 1]
            if not row then return false, "", "" end
            return true, row[1], row[2]
        end,
    }
end

test_ini = make_ini({
    supplies_start = {
        { "stalker_outfit", "1, 1.0" },
        { "exo_outfit", "1, 1.0" },
        { "ammo_5.45x39_fmj", "3, 1.0" },
    },
    supplies_start_ammo = {
        { "ammo_5.45x39_fmj", "3, 1.0" },
        { "ammo_9x19_fmj", "2, 1.0" },
    },
})
"""
    )
    lua.execute(SCRIPT.read_text(encoding="utf-8"))

    # Case 1: Normal supply followed by trader_ammo for 2nd player -> must NOT call buy_supplies again, must spawn 5 ammo via alife():create()
    lua.execute(
        """
buy_calls = {}
local inv = { stalker_outfit = true, exo_outfit = true }
local npc = {
    name = function() return "barman1222" end,
    id = function() return 1222 end,
    position = function() return {0,0,0} end,
    level_vertex_id = function() return 10 end,
    game_vertex_id = function() return 20 end,
    object = function(_, sec) return inv[sec] end,
    buy_supplies = function(_, ini, sect)
        table.insert(buy_calls, sect)
        inv = {}
        if sect == "supplies_start" then
            inv.stalker_outfit = true
            inv.exo_outfit = true
        end
    end,
}
local tt = { config = test_ini, current_buy_supplies = "supplies_start" }
on_supplied(npc, tt, "supplies_start")
trader_ammo(npc, tt)
assert(#buy_calls == 0, "trader_ammo must NOT call buy_supplies (which wipes stock), got: " .. tostring(#buy_calls))
assert(#created == 5, "expected 5 ammo boxes created for player 2, got: " .. tostring(#created))
assert(inv.stalker_outfit and inv.exo_outfit, "outfits must remain intact")

-- Case 2: Trader loaded from already-wiped save (current_buy_supplies set, cb_given nil, 0 outfits in inv)
-- Must restore supplies_start ONCE and then add 5 extra ammo boxes via alife():create().
created = {}
buy_calls = {}
inv = {}
local tt_wiped = { config = test_ini, current_buy_supplies = "supplies_start" }
trader_ammo(npc, tt_wiped)
assert(#buy_calls == 1 and buy_calls[1] == "supplies_start", "expected 1 restore buy_supplies(supplies_start)")
assert(inv.stalker_outfit and inv.exo_outfit, "restored outfits must remain intact")
assert(#created == 5, "expected 5 extra ammo boxes added after restore, got: " .. tostring(#created))

-- Case 3: Trader loaded from healthy save (already owns stalker_outfit) -> must NOT call buy_supplies
created = {}
buy_calls = {}
inv = { stalker_outfit = true }
local tt_ok = { config = test_ini, current_buy_supplies = "supplies_start" }
trader_ammo(npc, tt_ok)
assert(#buy_calls == 0, "healthy trader must not be restocked/wiped")
"""
    )
    print("TRADER_AMMO_LUA_TESTS_PASS")


if __name__ == "__main__":
    main()
