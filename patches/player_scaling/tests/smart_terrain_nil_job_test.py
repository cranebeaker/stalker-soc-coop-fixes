"""Offline Lua 5.1 test for patches/player_scaling/gamedata/scripts/smart_terrain.script nil job_data guards.

usage: python smart_terrain_nil_job_test.py   (needs `pip install lupa`)
"""
import os
import sys

import lupa.lua51 as lupa51

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "gamedata", "scripts", "smart_terrain.script")

fails = 0


def check(name, ok, info=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ((" : " + str(info)) if info != "" else ""))
    if not ok:
        fails += 1


HARNESS = r'''
local st_src = src
local E = {
    string = string, table = table, math = math, pairs = pairs, ipairs = ipairs,
    pcall = pcall, tonumber = tonumber, tostring = tostring, type = type,
    setmetatable = setmetatable, rawget = rawget, error = error, select = select,
    unpack = unpack, next = next, print = print,
}
E._G = E

-- Minimal class() shim matching X-Ray luabind class syntax: `class "Name" (Base)`
function E.class(name)
    local cls = {}
    cls.__index = cls
    E[name] = cls
    return function(base)
        cls.__base = base
        return cls
    end
end

E.cse_alife_smart_zone = {}
E.ini_file = function() return {} end
E.printf = function() end
E.print_table = function() end
E.abort = function(fmt, ...) error("ABORT: " .. string.format(fmt, ...)) end
E.db = { storage = {}, offline_objects = {}, actor = {} }
E.xr_logic = {
    switch_to_section = function() end,
    configure_schemes = function() end,
    determine_section_to_activate = function(obj, ltx, sec) return sec end,
    activate_by_section = function() end,
}
E.utils = {
    get_scheme_by_section = function(s) return "walker" end,
}
E.__on_no_job_calls = 0
E.player_scaling = {
    on_no_job = function(smart, npc_info)
        E.__on_no_job_calls = E.__on_no_job_calls + 1
        return true
    end,
}

local env = setmetatable({}, { __index = E, __newindex = E })
local chunk = assert(loadstring(src, "smart_terrain.script"))
setfenv(chunk, env)
chunk()
return E
'''

lua = lupa51.LuaRuntime(unpack_returned_tuples=True)
st_src = open(SCRIPT, "rb").read().decode("cp1251")
E = lua.eval("function(src) " + HARNESS + " end")(st_src)

# Build a minimal mock smart terrain instance bound to real se_smart_terrain methods
make_smart = lua.eval(r'''
function(E)
    local smart = setmetatable({
        _name = "test_smart",
        ltx = {},
        ltx_name = "test.ltx",
        jobs = {},
        job_data = {},
        dead_time = {},
        npc_info = {},
        npc_by_job_section = {},
    }, E.se_smart_terrain)
    function smart:name() return self._name end
    return smart
end
''')

# 1. allow_fallback picks a job directly from self.job_data (no .job_id field on job table)
s1 = make_smart(E)
s1.job_data[7] = lua.table_from({
    "section": "logic@test_smart_walker_1",
    "_prior": 10,
    "alife_task": lua.table_from({}),
})
npc1 = lua.table_from({
    "se_obj": lua.table_from({"id": 501, "name": lambda self: "npc_501"}),
    "job_id": -1,
    "job_prior": -1,
    "job_link": None,
    "begin_job": False,
    "stype": 0,
})
s1.npc_info[501] = npc1
ok1, err1 = lua.eval("function(s, n) local ok, err = pcall(s.select_npc_job, s, n, true) return ok, tostring(err or '') end")(s1, npc1)
check("allow_fallback assigns job_id without crashing on nil job_data", ok1 is True, "" if ok1 else err1)
check("allow_fallback sets npc_info.job_id=7 and begin_job=true", npc1.job_id == 7 and npc1.begin_job is True, f"job_id={npc1.job_id} begin_job={npc1.begin_job}")
check("allow_fallback registers npc_by_job_section", s1.npc_by_job_section["logic@test_smart_walker_1"] == 501)

# 2. Stale/missing job_data with selected_job_link == nil does not crash on job_data.section
s2 = make_smart(E)
# Give job_iterator a matching job id that is missing from job_data (simulating stale state)
s2.jobs[1] = lua.table_from({"_prior": 10, "job_id": 99, "npc_id": None})
npc2 = lua.table_from({
    "se_obj": lua.table_from({"id": 502, "name": lambda self: "npc_502"}),
    "job_id": -1,
    "job_prior": -1,
    "job_link": None,
    "begin_job": False,
    "stype": 0,
})
s2.npc_info[502] = npc2
before = E.__on_no_job_calls
ok2, err2 = lua.eval("function(s, n) local ok, err = pcall(s.select_npc_job, s, n, false) return ok, tostring(err or '') end")(s2, npc2)
check("missing job_data in begin_job guards cleanly instead of crashing", ok2 is True, "" if ok2 else err2)
check("missing job_data delegates to player_scaling.on_no_job", E.__on_no_job_calls == before + 1)

# 3. setup_logic called for a pending-release NPC (job_id == -1) does not crash
s3 = make_smart(E)
s3.npc_info[503] = lua.table_from({"job_id": -1, "stype": 0})
obj3 = lua.table_from({"id": lambda self: 503, "name": lambda self: "npc_503"})
ok3, err3 = lua.eval("function(s, o) local ok, err = pcall(s.setup_logic, s, o) return ok, tostring(err or '') end")(s3, obj3)
check("setup_logic returns safely when npc_data.job_id has no job_data", ok3 is True, "" if ok3 else err3)

# 4. setup_logic called for an object absent from npc_info does not crash
obj4 = lua.table_from({"id": lambda self: 504, "name": lambda self: "npc_504"})
ok4, err4 = lua.eval("function(s, o) local ok, err = pcall(s.setup_logic, s, o) return ok, tostring(err or '') end")(s3, obj4)
check("setup_logic returns safely when npc_info[id] is nil", ok4 is True, "" if ok4 else err4)

print(f"\nTOTAL FAILS: {fails}")
sys.exit(1 if fails else 0)
