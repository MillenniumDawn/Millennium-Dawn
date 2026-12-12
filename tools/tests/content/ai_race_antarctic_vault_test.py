from ai_race_state_model_test import ROOT, _named_block


def test_vault_bonus_reuses_eligible_laboratory_path():
    antarctica = (ROOT / "common/scripted_effects/00_antarctica_effects.txt").read_text(
        encoding="utf-8-sig"
    )
    race = (ROOT / "common/scripted_effects/00_ai_race_effects.txt").read_text(
        encoding="utf-8-sig"
    )
    clear = _named_block(antarctica, "antarctica_clear_laboratory_country_effects")
    apply = _named_block(
        antarctica, "antarctica_apply_station_laboratory_effects_to_controller"
    )
    module = _named_block(
        antarctica, "antarctica_apply_single_laboratory_module_effect"
    )
    metrics = _named_block(race, "ai_race_rebuild_country_metrics")

    assert "clear_variable = antarctica_ai_vault_tier" in clear
    assert "station_controller = THIS.id" in apply
    assert "station_fuel_storage > 0" in apply
    assert "compare = greater_than_or_equals" in apply
    for slot in range(6, 10):
        assert (
            f"NOT = {{ check_variable = {{ global.antarctica_station_module_slot_{slot}_blizzard_damaged^station_id > 0 }} }}"
            in apply
        )
    vault = module.split("station_lab_module = 11", 1)[1].split(
        "station_lab_module = 12", 1
    )[0]
    assert (
        "global.antarctica_station_tier^station_id > antarctica_ai_vault_tier" in vault
    )
    assert (
        "antarctica_ai_vault_tier = global.antarctica_station_tier^station_id" in vault
    )
    assert "ai_race_active = yes" in metrics
    assert (
        "value = antarctica_ai_vault_tier multiply = 2 clamp = { min = 0 max = 6 }"
        in metrics
    )
    assert metrics.index(
        "add_to_variable = { ai_race_capability_external"
    ) < metrics.index("ai_race_repair_country_state")
    assert "country_owned_station_ids" not in metrics
