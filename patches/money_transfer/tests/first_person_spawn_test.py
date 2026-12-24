"""Lua 5.1 unit test for client first-person camera enforcement in bind_stalker.dscript."""
from pathlib import Path
import lupa.lua51 as lupa

SCRIPT = Path(__file__).resolve().parent.parent / "gamedata/scripts/bind_stalker.dscript"


def main() -> None:
    src = SCRIPT.read_text(encoding="utf-8")
    rt = lupa.LuaRuntime(unpack_returned_tuples=True)
    rt.execute(
        """
        local now = 100
        local is_client = true
        local local_id = 42
        local fp_calls = 0
        local cmds = {}
        local money_calls = 0

        function OnClient() return is_client end
        function LocalActor() return local_id end
        function time_global() return now end
        function set_first_person() fp_calls = fp_calls + 1 end
        function get_console()
            return { execute = function(_, c) cmds[#cmds + 1] = c end }
        end
        coop_money = { ensure = function() money_calls = money_calls + 1 end }
        mp_actor_binder = { update = function() end }

        __test = {
            set_now = function(v) now = v end,
            set_client = function(v) is_client = v end,
            get_fp = function() return fp_calls end,
            get_cmds = function() return cmds end,
            get_money = function() return money_calls end,
        }
        """
    )
    rt.execute(src)
    rt.execute(
        """
        local alive = true
        local obj = { id = function() return 42 end, alive = function() return alive end }
        local binder = { object = obj }

        -- Server does not touch camera
        __test.set_client(false)
        mp_actor_binder.update(binder, 16)
        assert(__test.get_fp() == 0, "server should not call set_first_person")
        assert(__test.get_money() == 1, "coop_money.ensure still runs")

        -- Client initial spawn: forces 1st person and unbinds cam_2/cam_3
        __test.set_client(true)
        mp_actor_binder.update(binder, 16)
        assert(__test.get_fp() == 1, "spawn call")
        local cmds = __test.get_cmds()
        assert(#cmds == 2 and cmds[1] == "unbind cam_2" and cmds[2] == "unbind cam_3", "unbind cam_2/cam_3")

        -- Before 1s settle: no extra call
        __test.set_now(600)
        mp_actor_binder.update(binder, 16)
        assert(__test.get_fp() == 1, "no call before settle")

        -- After 1s settle: one settle call, then quiet during normal gameplay
        __test.set_now(1200)
        mp_actor_binder.update(binder, 16)
        assert(__test.get_fp() == 2, "settle call")
        __test.set_now(10000)
        mp_actor_binder.update(binder, 16)
        assert(__test.get_fp() == 2, "no calls during gameplay")

        -- Death + respawn re-triggers enforcement
        alive = false
        mp_actor_binder.update(binder, 16)
        alive = true
        __test.set_now(11000)
        mp_actor_binder.update(binder, 16)
        assert(__test.get_fp() == 3, "re-enforced after respawn")
        """
    )
    print("FIRST_PERSON_SPAWN_LUA_TESTS_PASS")


if __name__ == "__main__":
    main()
