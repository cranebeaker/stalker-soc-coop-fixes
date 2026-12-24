"""Offline Lua 5.1 unit test for patches/weapon_damage_ui/gamedata/scripts/ui_wpn_params.dscript."""
from pathlib import Path
import lupa.lua51 as lupa

DSCRIPT = Path(__file__).resolve().parents[1] / "gamedata" / "scripts" / "ui_wpn_params.dscript"


def main() -> None:
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)
    lua.execute(
        """
local data = {
    wpn_g36 = { hit_power = 0.65, ammo_class = "ammo_5.56x45_ss190, ammo_5.56x45_ap" },
    wpn_ak74 = { hit_power = 1.30, ammo_class = "ammo_5.45x39_fmj, ammo_5.45x39_ap" },
    wpn_pm = { hit_power = 0.89, ammo_class = "ammo_9x18_fmj, ammo_9x18_pmm" },
    wpn_vintorez = { hit_power = 1.00, ammo_class = "ammo_9x39_pab9, ammo_9x39_ap" },
    wpn_svd = { hit_power = 1.00, ammo_class = "ammo_7.62x54_7h1, ammo_7.62x54_ap" },
    wpn_saiga12 = { hit_power = 0.85, ammo_class = "ammo_12x76_zhekan, ammo_12x70_buck" },
    wpn_toz34 = { hit_power = 1.10, ammo_class = "ammo_12x70_buck, ammo_12x76_zhekan" },
    wpn_gauss = { hit_power = 80.0, ammo_class = "ammo_gauss" },
    wpn_no_ammo = { hit_power = 0.60 },
    up_hp_boost = { hit_power = 1.45 },
    up_caliber_9x39 = { ammo_class = "ammo_9x39_pab9, ammo_9x39_ap" },
    ["ammo_5.56x45_ss190"] = { k_hit = 0.35, buck_shot = 1 },
    ["ammo_5.45x39_fmj"] = { k_hit = 0.33, buck_shot = 1 },
    ["ammo_9x18_fmj"] = { k_hit = 0.62, buck_shot = 1 },
    ["ammo_9x39_pab9"] = { k_hit = 0.65, buck_shot = 1 },
    ["ammo_7.62x54_7h1"] = { k_hit = 1.00, buck_shot = 1 },
    ["ammo_12x76_zhekan"] = { k_hit = 1.35, buck_shot = 1 },
    ["ammo_12x70_buck"] = { k_hit = 0.36, buck_shot = 13 },
    ["ammo_gauss"] = { k_hit = 2.00, buck_shot = 1 },
}

function system_ini()
    return {
        section_exist = function(_, s) return data[s] ~= nil end,
        line_exist = function(_, s, k) return data[s] ~= nil and data[s][k] ~= nil end,
        r_float = function(_, s, k) return data[s][k] end,
        r_string = function(_, s, k) return data[s][k] end,
    }
end

function parse_names(s)
    local t = {}
    for w in string.gmatch(s, "[^,%s]+") do
        table.insert(t, w)
    end
    return t
end

function normalize(val, min, max)
    local d = 100 * (val - min) / (max - min)
    if d < 0 then return 0 end
    return d
end

function normalizeMP(val)
    if val > 100 then val = 100 elseif val < 1 then val = 1 end
    return val
end

function read_if_exist(section, value, default)
    local ltx = system_ini()
    if ltx:section_exist(section) and ltx:line_exist(section, value) then
        return ltx:r_float(section, value)
    else
        return default
    end
end

function read_float(wpn_section, upgr_sections, param)
    local ltx = system_ini()
    local res = ltx:r_float(wpn_section, param)
    if upgr_sections == nil or upgr_sections == "" then
        return res
    end
    for _, sect in pairs(parse_names(upgr_sections)) do
        if param == "hit_power" then
            if res < read_if_exist(sect, param, 0) then
                res = read_if_exist(sect, param, 0)
            end
        else
            res = res + read_if_exist(sect, param, 0)
        end
    end
    return res
end
"""
    )
    lua.execute(DSCRIPT.read_text(encoding="utf-8"))
    g = lua.globals()

    g36 = g.GetDamageMP("wpn_g36", "")
    ak = g.GetDamageMP("wpn_ak74", "")
    pm = g.GetDamageMP("wpn_pm", "")
    vss = g.GetDamageMP("wpn_vintorez", "")
    svd = g.GetDamageMP("wpn_svd", "")
    saiga = g.GetDamageMP("wpn_saiga12", "")
    toz = g.GetDamageMP("wpn_toz34", "")
    gauss = g.GetDamageMP("wpn_gauss", "")
    no_ammo = g.GetDamage("wpn_no_ammo", "")
    ak_up = g.GetDamageMP("wpn_ak74", "up_hp_boost")
    ak_cal = g.GetDamageMP("wpn_ak74", "up_caliber_9x39")

    assert g36 < ak < pm < vss < svd < saiga < toz < gauss, (g36, ak, pm, vss, svd, saiga, toz, gauss)
    assert 25 < ak < 35, ak
    assert 40 < vss < 50, vss
    assert 60 < svd < 75, svd
    assert gauss == 100.0, gauss
    assert g.GetDamage("wpn_gauss", "") == 100.0
    assert 35 < no_ammo < 45, no_ammo
    assert ak_up > ak, (ak, ak_up)
    assert ak_cal > ak, (ak, ak_cal)
    print(
        f"PASS: g36={g36:.1f} ak={ak:.1f} pm={pm:.1f} vss={vss:.1f} "
        f"svd={svd:.1f} saiga={saiga:.1f} toz={toz:.1f} gauss={gauss:.1f} "
        f"ak_up={ak_up:.1f} ak_cal={ak_cal:.1f}"
    )


if __name__ == "__main__":
    main()
