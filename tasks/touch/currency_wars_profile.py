"""手机货币战争的局部阵容配置。只生成本局的策略参数，不改动共享策略表。"""

import json
import re
from dataclasses import dataclass, replace

from tasks.weekly import currency_wars_strategy as strategy


PROFILE_MAX_BYTES = 8192
_RULES = frozenset({"front", "back", "stars", "level_from", "three_star_level", "reserve_gold", "equipment_focus"})


@dataclass(frozen=True)
class ResolvedProfile:
    lineup: strategy.Lineup | None
    reserve_gold: int
    equipment_focus: frozenset[str] | None


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("策略配置有重复字段或重复的追星角色")
        result[key] = value
    return result


def _read_profile(raw: str) -> dict:
    if not isinstance(raw, str) or len(raw) > PROFILE_MAX_BYTES:
        raise ValueError("策略配置必须是 8 KiB 以内的 JSON 文本")
    try:
        size = len(raw.encode("utf-8"))
    except UnicodeEncodeError:
        raise ValueError("策略配置必须使用 UTF-8 编码") from None
    if size > PROFILE_MAX_BYTES:
        raise ValueError("策略配置不能超过 8 KiB")
    try:
        data = json.loads(raw, object_pairs_hook=_unique_object)
    except (json.JSONDecodeError, RecursionError):
        raise ValueError("策略配置的 JSON 格式错误或嵌套过深") from None
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("策略配置必须是包含 version 整数 1 的 JSON 对象")
    if data.keys() - {"version", "base"} - _RULES:
        raise ValueError("策略配置包含不支持的字段，请按示例检查字段名")
    if not _RULES.intersection(data):
        raise ValueError("策略配置至少需要一项站位、追星、升级、金币或配装规则")
    return data


def _order(names, original: tuple[str, ...], side: str) -> tuple[str, ...]:
    if not isinstance(names, list) or not names or any(name not in original for name in names):
        raise ValueError(f"策略配置的{side}必须从以下角色中选择至少一位：{'、'.join(original)}")
    if len(set(names)) != len(names):
        raise ValueError(f"策略配置的{side}角色不能重复")
    return (*names, *(name for name in original if name not in names))


def _stars(values, lineup: strategy.Lineup) -> tuple[tuple[str, int], ...]:
    if not isinstance(values, dict) or not values or values.keys() - set(lineup.preferences):
        raise ValueError("策略配置的 stars 需填写本阵容的角色名和目标星级")
    if any(type(value) is not int or value not in (2, 3) for value in values.values()):
        raise ValueError("策略配置的追星目标必须是整数 2 或 3")
    if lineup.a820 and values.get(lineup.core, 3) != 3:
        raise ValueError("A820 的那刻夏固定追三星")
    # 上游按 stars 的迭代顺序给商店商品打分，不让 JSON 对象的键顺序改变购买优先级。
    targets = dict(lineup.stars)
    targets.update((name, values[name]) for name in lineup.preferences if name in values)
    return tuple(targets.items())


def _level_from(value, mode: str) -> tuple[int, int]:
    if not isinstance(value, str) or not re.fullmatch(r"[1-3]-[1-9]", value):
        raise ValueError("策略配置的 level_from 需填入节点编号，例如 1-5")
    plane, node = int(value[0]), int(value[2])
    # 与上游 BOSS_STAGES 对齐，校验配置时无需初始化截图或游戏控制器。
    limit = ((6, 5, 5) if mode == "overclock" else (9, 7, 7))[plane - 1]
    if node > limit:
        raise ValueError(f"策略配置的 level_from 超出当前模式的范围，第 {plane} 位面最多到 {plane}-{limit}")
    return plane, node


def resolve_profile(raw: str, selected: str, mode: str) -> ResolvedProfile:
    """selected 须为模式回退后的策略 ID。续局时按存档的模式重新校验。"""
    if selected not in strategy.STRATEGY_NAMES or mode not in ("normal", "overclock"):
        raise ValueError("请先选择有效的货币战争策略和模式")
    if selected == strategy.A820_ANAXA and mode != "normal":
        raise ValueError("A820 策略仅支持标准博弈")
    lineup = strategy.LINEUPS.get(selected)
    focus = strategy.EQUIPMENT_FOCUS.get(selected)
    if raw == "":
        return ResolvedProfile(lineup, 0, focus)
    if lineup is None:
        raise ValueError("通用策略不使用固定阵容，请清除自定义配置或改用指定阵容")
    data = _read_profile(raw)
    if data.get("base") != selected:
        raise ValueError(f"策略配置的 base 与实际阵容不符，请匹配 {selected} 或清除自定义配置")
    if lineup.a820 and {"level_from", "three_star_level"}.intersection(data):
        raise ValueError("A820 自带升级规则，请移除 level_from 和 three_star_level")

    reserve = data.get("reserve_gold", 0)
    if type(reserve) is not int or not 0 <= reserve <= 99:
        raise ValueError("策略配置的 reserve_gold 必须是 0 至 99 的整数")
    if "equipment_focus" in data:
        if lineup.a820:
            raise ValueError("A820 自带配装规则，请移除 equipment_focus")
        names = data["equipment_focus"]
        if (not isinstance(names, list) or not names or any(name not in lineup.front + lineup.back for name in names)
                or len(set(names)) != len(names)):
            raise ValueError("策略配置的 equipment_focus 需填写本阵容的前台或后台角色列表，至少一位且不能重复")
        focus = frozenset(names)

    overrides = {}
    if "front" in data:
        overrides["front"] = _order(data["front"], lineup.front, "前台")
    if "back" in data:
        overrides["back"] = _order(data["back"], lineup.back, "后台")
    if "stars" in data:
        overrides["stars"] = _stars(data["stars"], lineup)
    if "level_from" in data:
        overrides["level_from"] = _level_from(data["level_from"], mode)
    if "three_star_level" in data:
        level = data["three_star_level"]
        if type(level) is not int or not 3 <= level <= 10:
            raise ValueError("策略配置的 three_star_level 必须是 3 至 10 的整数")
        overrides["three_star_level"] = level
    return ResolvedProfile(replace(lineup, **overrides) if overrides else lineup, reserve, focus)


def apply_profile(raw: str, selected: str, mode: str) -> strategy.Lineup | None:
    """仅需阵容或校验配置时保留简化接口。"""
    return resolve_profile(raw, selected, mode).lineup
