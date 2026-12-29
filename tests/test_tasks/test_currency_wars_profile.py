"""触屏自定义阵容必须改变实际决策，并且不能影响下一局或桌面端。"""

import json
from dataclasses import replace

import pytest

from tasks.touch.currency_wars_profile import PROFILE_MAX_BYTES, apply_profile, resolve_profile
from tasks.weekly import currency_wars_strategy as policy


def profile(base=policy.HIGH_ANAXA, **rules):
    return json.dumps({"version": 1, "base": base, **rules}, ensure_ascii=False)


@pytest.mark.parametrize("selected", policy.STRATEGY_NAMES)
def test_empty_profile_keeps_all_builtin_strategies(selected):
    assert apply_profile("", selected, "normal") is policy.LINEUPS.get(selected)


@pytest.mark.parametrize("selected", policy.LINEUPS)
def test_custom_profile_does_not_leak_to_next_match(selected):
    original = policy.LINEUPS[selected]
    original_targets = dict(original.stars)
    raw = profile(selected, back=[original.back[-1]], stars={"花火": 3})
    changed = apply_profile(raw, selected, "normal")
    assert changed.back == (original.back[-1], *original.back[:-1])
    assert changed.front == original.front
    assert changed.cores == original.cores
    assert dict(changed.stars)["花火"] == 3
    assert apply_profile("", selected, "normal") is original
    assert dict(original.stars) == original_targets


def test_new_star_targets_follow_builtin_priority_regardless_of_json_key_order():
    first = profile(stars={"风堇": 2, "知更鸟": 3})
    second = profile(stars={"知更鸟": 3, "风堇": 2})
    one, two = (apply_profile(raw, policy.HIGH_ANAXA, "normal") for raw in (first, second))
    assert one == two
    assert one.stars == (*policy.LINEUPS[policy.HIGH_ANAXA].stars, ("知更鸟", 3), ("风堇", 2))


def test_profile_changes_slot_priority_exp_and_purchase_decisions():
    raw = profile(front=["那刻夏", "星期日", "花火"], back=["寒鸦"], stars={"花火": 3},
                  level_from="1-5", three_star_level=8)
    original = policy.LINEUPS[policy.HIGH_ANAXA]
    changed = apply_profile(raw, policy.HIGH_ANAXA, "overclock")
    sparkle = policy.Unit("花火", True, False, stars=2)
    sunday = policy.Unit("星期日", True, False, stars=2)
    core = policy.Unit("那刻夏", True, False, stars=2)
    slots = (
        policy.Slot("front", 0, (1, 1), True, core),
        policy.Slot("front", 1, (2, 1), True, sparkle),
        policy.Slot("front", 2, (3, 1), False),
        policy.Slot("bench", 0, (1, 2), True, sunday),
        policy.Slot("bench", 1, (2, 2), False),
        policy.Slot("bench", 2, (3, 2), False),
    )
    board = policy.Board("1-4", 30, 85, 2, 2, 3, (0, 4), slots, original)
    custom = replace(board, lineup=changed)
    assert policy.slot_priority(board, sunday, "front") < policy.slot_priority(board, sparkle, "front")
    assert policy.slot_priority(custom, sunday, "front") > policy.slot_priority(custom, sparkle, "front")
    assert policy.should_buy_exp(board, 4)
    assert not policy.should_buy_exp(custom, 4)
    assert policy.should_buy_exp(replace(custom, stage="1-5"), 4)
    offer = policy.Offer("花火", 2, (1, 2), 0, front=True)
    assert policy.shop_purchase(replace(board, level=8), (offer,)) is None
    assert policy.shop_purchase(replace(custom, level=7), (offer,)) is None
    assert policy.shop_purchase(replace(custom, level=8), (offer,)) == offer


@pytest.mark.parametrize("raw", [
    None, b"{}", [], 0, " ", "{", "[]", "null", "{}", "true", "NaN",
    '[' * 1900 + ']' * 1900, "\ud800",
    '{"version":1,"version":1,"base":"s2_anaxa_high","stars":{"花火":3}}',
    '{"version":1,"base":"s2_anaxa_high","stars":{"花火":3,"花火":2}}',
    profile(), profile(version=True, stars={"花火": 3}), profile(version=1.0, stars={"花火": 3}),
    profile(base=None, front=["花火"]), profile(base="s2_anaxa", front=["花火"]),
    profile(base=policy.A820_ANAXA, stars={"花火": 3}), profile(core="花火", front=["花火"]),
    profile(front=["花火", "花火"]), profile(front=["寒鸦"]), profile(back=["那刻夏"]),
    profile(back=[{}]), profile(front=[]), profile(front="花火"), profile(front=None),
    profile(stars=[]), profile(stars={}), profile(stars={"未知角色": 2}),
    profile(stars={"花火": True}), profile(stars={"花火": 1}), profile(stars={"花火": 4}),
    profile(stars={"花火": 2.0}), profile(stars={"花火": "2"}),
    profile(three_star_level=2), profile(three_star_level=11), profile(three_star_level=7.0),
    profile(level_from=[1, 4]), profile(level_from="0-5"), profile(level_from="1-0"),
    profile(level_from="１-５"), profile(level_from="1-7"), profile(level_from="2-6"),
    profile(level_from="3-6"), profile(level_from="4-1"), profile(level_from="1-1\n"),
])
def test_profile_rejects_invalid_or_incompatible_values(raw):
    with pytest.raises(ValueError):
        apply_profile(raw, policy.HIGH_ANAXA, "overclock")


def test_profile_size_is_limited_in_utf8_bytes():
    raw = profile(stars={"花火": 3})
    at_limit = raw + " " * (PROFILE_MAX_BYTES - len(raw.encode("utf-8")))
    assert apply_profile(at_limit, policy.HIGH_ANAXA, "normal")
    with pytest.raises(ValueError, match="KiB"):
        apply_profile(at_limit + " ", policy.HIGH_ANAXA, "normal")


def test_no_cross_mode_or_cross_strategy_fallback():
    raw = profile(policy.A820_ANAXA, back=["白露"])
    with pytest.raises(ValueError, match="A820"):
        apply_profile(raw, policy.A820_ANAXA, "overclock")
    with pytest.raises(ValueError, match="base"):
        apply_profile(raw, policy.HIGH_ANAXA, "overclock")
    with pytest.raises(ValueError, match="通用"):
        apply_profile(raw, policy.DEFAULT_STRATEGY, "normal")


@pytest.mark.parametrize("rules", [{"level_from": "1-2"}, {"three_star_level": 9}, {"stars": {"那刻夏": 2}}])
def test_a820_rejects_overrides_of_fixed_rules(rules):
    with pytest.raises(ValueError, match="A820"):
        apply_profile(profile(policy.A820_ANAXA, **rules), policy.A820_ANAXA, "normal")


def test_stage_bounds_match_upstream_modes():
    from tasks.weekly.currency_wars import BOSS_STAGES

    for mode, stages in BOSS_STAGES.items():
        for stage in stages:
            plane, last = map(int, stage.split("-"))
            assert apply_profile(profile(level_from=stage), policy.HIGH_ANAXA, mode).level_from == (plane, last)
            with pytest.raises(ValueError):
                apply_profile(profile(level_from=f"{plane}-{last + 1}"), policy.HIGH_ANAXA, mode)


@pytest.mark.parametrize("selected", policy.STRATEGY_NAMES)
def test_resolve_builtin_rules_are_preserved(selected):
    settings = resolve_profile("", selected, "normal")
    assert settings.reserve_gold == 0
    assert settings.equipment_focus is policy.EQUIPMENT_FOCUS.get(selected)
    assert settings.lineup is policy.LINEUPS.get(selected)


@pytest.mark.parametrize("selected", policy.LINEUPS)
@pytest.mark.parametrize("gold", [0, 1, 99])
def test_gold_reserve_works_for_every_fixed_lineup(selected, gold):
    settings = resolve_profile(profile(selected, reserve_gold=gold), selected, "normal")
    assert settings.reserve_gold == gold
    assert settings.equipment_focus is policy.EQUIPMENT_FOCUS.get(selected)
    assert settings.lineup is policy.LINEUPS[selected]


@pytest.mark.parametrize("selected", [policy.HIGH_ANAXA, policy.HIGH_FIREFLY, policy.HIGH_SERVAL])
def test_equipment_and_economy_do_not_modify_other_matches(selected):
    lineup = policy.LINEUPS[selected]
    names = [lineup.front[0], lineup.back[0]]
    raw = profile(selected, reserve_gold=3, equipment_focus=names, level_from="1-5")
    settings = resolve_profile(raw, selected, "overclock")
    assert settings.equipment_focus == frozenset(names)
    assert settings.reserve_gold == 3
    assert settings.lineup == apply_profile(raw, selected, "overclock") == replace(lineup, level_from=(1, 5))
    builtin = resolve_profile("", selected, "overclock")
    assert builtin.reserve_gold == 0 and builtin.equipment_focus is policy.EQUIPMENT_FOCUS.get(selected)


@pytest.mark.parametrize("rules", [
    {"reserve_gold": value} for value in (-1, 100, True, 2.0, None, "9", [])
] + [
    {"equipment_focus": value} for value in ([], None, "花火", ["流萤"], ["花火", "花火"], [{}], {"花火": 1})
])
def test_invalid_economy_or_equipment_rules_are_rejected(rules):
    with pytest.raises(ValueError):
        apply_profile(profile(**rules), policy.HIGH_ANAXA, "normal")


def test_fixed_equipment_and_generic_strategy_cannot_be_overridden():
    with pytest.raises(ValueError, match="A820"):
        resolve_profile(profile(policy.A820_ANAXA, equipment_focus=["花火"]), policy.A820_ANAXA, "normal")
    with pytest.raises(ValueError, match="通用"):
        resolve_profile(profile(policy.DEFAULT_STRATEGY, reserve_gold=5), policy.DEFAULT_STRATEGY, "normal")
