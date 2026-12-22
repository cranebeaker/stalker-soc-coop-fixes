"""Offline Lua 5.1 test for patches/door_sync (ph_door.dscript and utils.dscript).

usage: python door_sync_mock_test.py   (needs `pip install lupa`)
"""
import os
import sys

import lupa.lua51 as lupa51

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "gamedata", "scripts")
PH_DOOR_DSCRIPT = os.path.join(SCRIPTS, "ph_door.dscript")
UTILS_DSCRIPT = os.path.join(SCRIPTS, "utils.dscript")

fails = 0


def check(name, ok, info=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ((" : " + str(info)) if info != "" else ""))
    if not ok:
        fails += 1


PH_DOOR_HARNESS = r'''
local dscript_src = src
local E = {
    pairs = pairs, ipairs = ipairs, pcall = pcall, tostring = tostring, type = type,
    setmetatable = setmetatable, error = error,
}
E._G = E
E.__side = "client"
E.OnClient = function() return E.__side == "client" end
E.OnServer = function() return E.__side == "server" end
E.db = { storage = {} }

-- Minimal faithful model of xrMPE ph_door.script action_door:reset_scheme
local action_door = {}
action_door.__index = action_door
E.action_door = action_door

function action_door.new(id, closed)
    local self = setmetatable({}, action_door)
    self.object = { id = function() return id end }
    self.st = { closed = closed }
    self.just_connected = true
    self.initialized = false
    self._opened = false
    self.open_calls = {}
    self.close_calls = {}
    return self
end

function action_door:is_open() return self._opened end
function action_door:is_closed() return not self._opened end
function action_door:open_door(disable_snd)
    self._opened = true
    self.open_calls[#self.open_calls + 1] = disable_snd and true or false
end
function action_door:close_door(disable_snd)
    self._opened = false
    self.close_calls[#self.close_calls + 1] = disable_snd and true or false
end

function action_door:reset_scheme(loading)
    self.initialized = false
    local disable_snd = false
    if not self.st.script_used_more_than_once then
        disable_snd = true
        self.st.script_used_more_than_once = true
    end
    if self.st.closed then
        if self:is_closed() then disable_snd = true end
        if E.OnServer() then self:close_door(disable_snd) end
    else
        if E.OnServer() then self:open_door(disable_snd) end
    end
    if E.OnClient() then
        if self.just_connected then
            if E.db.storage[self.object:id()].door_opened then
                self:open_door(true)
            else
                self:close_door(true)
            end
            self.just_connected = false
        else
            E.db.storage[self.object:id()].door_opened = self:is_open()
        end
    end
    self.initialized = true
end

local env = setmetatable({}, { __index = E, __newindex = E })
local chunk = assert(loadstring(dscript_src, "ph_door.dscript"))
setfenv(chunk, env)
chunk()
return E
'''

UTILS_HARNESS = r'''
local dscript_src = src
local E = { pairs = pairs, type = type, setmetatable = setmetatable }
E._G = E
E.db = { mp_actors = {} }

function E.any_player_in_zone(npc, zone)
    for k, v in pairs(E.db.mp_actors) do
        if zone:inside(v:position()) then
            return true
        end
    end
    return false
end

local env = setmetatable({}, { __index = E, __newindex = E })
local chunk = assert(loadstring(dscript_src, "utils.dscript"))
setfenv(chunk, env)
chunk()
return E
'''

lua = lupa51.LuaRuntime(unpack_returned_tuples=True)

# --- ph_door.dscript tests ---
ph_src = open(PH_DOOR_DSCRIPT, "r", encoding="utf-8").read()
E = lua.eval("function(src) " + PH_DOOR_HARNESS + " end")(ph_src)

# 1. Client connects to a physic_object door with active closed=false (e.g. yan_door_trader_2_1)
E.__side = "client"
E.db.storage[101] = lua.table_from({})  # door_opened is nil for physic_object
d1 = E.action_door.new(101, False)
d1.reset_scheme(d1, False)
check("client connect physic_object closed=false opens door", d1.is_open(d1) is True, f"open_calls={len(d1.open_calls)} close_calls={len(d1.close_calls)}")
check("client connect physic_object closed=false does not close door", len(d1.close_calls) == 0)

# 2. Client connects to a physic_object door with active closed=true (e.g. esc_trader_door while outside)
E.db.storage[102] = lua.table_from({})
d2 = E.action_door.new(102, True)
d2.reset_scheme(d2, False)
check("client connect physic_object closed=true closes door", d2.is_closed(d2) is True)

# 3. Same client walks into esc_sr_no_weapon_space_restrictor -> switches to ph_door@open (closed=false)
#    while server already had door open (no GE_DOOR_CHANGES_STATE arrives)
d2.st.closed = False
d2.reset_scheme(d2, False)
check("client switch to closed=false opens door silently and updates door_opened", d2.is_open(d2) is True and len(d2.open_calls) == 1 and d2.open_calls[1] is True and E.db.storage[102].door_opened is True)

# 4. Calling reset_scheme again when already open does not double-open
d2.reset_scheme(d2, False)
check("client already open does not re-call open_door", len(d2.open_calls) == 1)

# 5. Real physic_door with explicit door_opened=false overrides closed=false on just_connected
E.db.storage[103] = lua.table_from({"door_opened": False})
d3 = E.action_door.new(103, False)
d3.reset_scheme(d3, False)
check("physic_door explicit door_opened=false preserved on connect", d3.is_closed(d3) is True)

# 6. Real physic_door with explicit door_opened=true opens even if section says closed=true
E.db.storage[104] = lua.table_from({"door_opened": True})
d4 = E.action_door.new(104, True)
d4.reset_scheme(d4, False)
check("physic_door explicit door_opened=true preserved on connect", d4.is_open(d4) is True)

# 7. Server path untouched
E.__side = "server"
E.db.storage[105] = lua.table_from({})
d5 = E.action_door.new(105, False)
d5.reset_scheme(d5, False)
check("server opens closed=false door normally", d5.is_open(d5) is True and len(d5.open_calls) == 1)

# --- utils.dscript tests ---
u_src = open(UTILS_DSCRIPT, "r", encoding="utf-8").read()
U = lua.eval("function(src) " + UTILS_HARNESS + " end")(u_src)

# 8. zone == nil returns false instead of throwing nil-index error
U.db.mp_actors[1] = lua.table_from({"position": lambda self: lua.table_from({"x": 0, "y": 0, "z": 0})})
check("any_player_in_zone(npc, nil) returns false safely", U.any_player_in_zone(None, None) is False)

# 9. db.mp_actors == nil returns false safely
zone_in = lua.table_from({"inside": lambda self, pos: True})
zone_out = lua.table_from({"inside": lambda self, pos: False})
U.db.mp_actors = None
check("any_player_in_zone with nil db.mp_actors returns false", U.any_player_in_zone(None, zone_in) is False)

# 10. Normal inside/outside checks still work
U.db.mp_actors = lua.table_from({1: lua.table_from({"position": lambda self: lua.table_from({"x": 1, "y": 2, "z": 3})})})
check("any_player_in_zone returns true when player inside", U.any_player_in_zone(None, zone_in) is True)
check("any_player_in_zone returns false when player outside", U.any_player_in_zone(None, zone_out) is False)

print(f"\nTOTAL FAILS: {fails}")
sys.exit(1 if fails else 0)
