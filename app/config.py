"""读取本地配置与点击校准。用户开关在 config.json，点击框在 data/calibration.json。"""

from __future__ import annotations

import copy
from pathlib import Path

from .jsonutil import read_json, write_json
from .paths import CALIBRATION_PATH, CONFIG_PATH

_USER_DEFAULTS = {
    "window_title_keywords": ["BrownDust", "棕色尘埃"],
    "min_effective_5star": 4,
    "sound_enabled": True,
    "collect_mode": False,
    "stop_on_cycles": False,
    "stop_on_expected": False,
    "max_cycles": 30,
    "action_interval_min_ms": 400,
    "action_interval_max_ms": 1200,
    "want_any_enabled": False,
    "want_ok_enabled": False,
    "want_star_enabled": False,
    "want_any_min": 6,
    "want_ok_min": 4,
    "want_star_min": 1,
    "want_star_ok_min": 2,
    "stop_hotkey": "F8",
    "match_threshold": 0.75,
    "max_unidentified": 3,
}

_CALIB_DEFAULTS = {
    "click_reroll": [0.76194, 0.927664],
    "click_dialog_confirm": [0.544328, 0.626741],
    "click_skip": [0.922486, 0.055732],
    "click_reroll_box": [0.721556, 0.906855, 0.802325, 0.948473],
    "click_dialog_confirm_box": [0.512108, 0.61002, 0.576548, 0.643462],
    "click_skip_box": [0.912439, 0.042783, 0.932532, 0.068681],
    "result_slots": {
        "count": 10,
        "centers_x": [
            0.216496,
            0.279263,
            0.34103,
            0.403837,
            0.466564,
            0.533536,
            0.596303,
            0.65867,
            0.720837,
            0.783604,
        ],
        "center_y": 0.489885,
        "size": [0.05606, 0.458588],
    },
}

_USER_KEYS = frozenset(_USER_DEFAULTS)
_CALIB_KEYS = frozenset(_CALIB_DEFAULTS)
_LEGACY_KEYS = frozenset(
    {
        "delay_after_focus_ms",
        "delay_after_reroll_ms",
        "delay_after_confirm_ms",
        "delay_skip_retry_ms",
        "delay_after_skip_ms",
    }
)

ACTION_INTERVAL_FLOOR_MS = 200
ACTION_INTERVAL_CEILING_MS = 8000
ACTION_INTERVAL_DEFAULT_MIN_MS = 400
ACTION_INTERVAL_DEFAULT_MAX_MS = 1200
MAX_CYCLES_FLOOR = 1
MAX_CYCLES_CEILING = 999


def clamp_action_interval(low: int, high: int) -> tuple[int, int]:
    low = min(max(int(low), ACTION_INTERVAL_FLOOR_MS), ACTION_INTERVAL_CEILING_MS)
    high = min(max(int(high), ACTION_INTERVAL_FLOOR_MS), ACTION_INTERVAL_CEILING_MS)
    if high < low:
        high = low
    return low, high


def clamp_max_cycles(value) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = 30
    return min(max(n, MAX_CYCLES_FLOOR), MAX_CYCLES_CEILING)


def _pick(raw: dict, keys: frozenset[str]) -> dict:
    return {key: raw[key] for key in keys if key in raw}


def _normalize_user(data: dict) -> dict:
    data["action_interval_min_ms"], data["action_interval_max_ms"] = clamp_action_interval(
        data.get("action_interval_min_ms", ACTION_INTERVAL_DEFAULT_MIN_MS),
        data.get("action_interval_max_ms", ACTION_INTERVAL_DEFAULT_MAX_MS),
    )
    data["max_cycles"] = clamp_max_cycles(data.get("max_cycles", 30))
    return {key: data[key] for key in _USER_DEFAULTS}


def _normalize_calib(data: dict) -> dict:
    payload = {key: copy.deepcopy(data[key]) for key in _CALIB_DEFAULTS}
    slots = payload.get("result_slots")
    if not isinstance(slots, dict):
        payload["result_slots"] = copy.deepcopy(_CALIB_DEFAULTS["result_slots"])
    return payload


def load_config(path: Path | None = None) -> dict:
    if path is None:
        migrate_legacy_calibration()
    target = path or CONFIG_PATH
    data = dict(_USER_DEFAULTS)
    raw = read_json(target, default={})
    if isinstance(raw, dict) and raw:
        data.update(_pick(raw, _USER_KEYS))
        leftover = any(key in raw for key in _CALIB_KEYS | _LEGACY_KEYS)
        if leftover:
            write_json(target, _normalize_user(data))
    return _normalize_user(data)


def save_config(updates: dict, path: Path | None = None) -> dict:
    target = path or CONFIG_PATH
    data = load_config(target)
    data.update(_pick(updates, _USER_KEYS))
    data = _normalize_user(data)
    write_json(target, data)
    return data


def migrate_legacy_calibration() -> bool:
    """旧版把点击框写在 config.json 里；只在还没有校准文件时搬一次。"""
    if CALIBRATION_PATH.exists() or not CONFIG_PATH.exists():
        return False
    old = read_json(CONFIG_PATH, default={})
    if not isinstance(old, dict):
        return False
    migrated = _pick(old, _CALIB_KEYS)
    if not migrated:
        return False
    data = copy.deepcopy(_CALIB_DEFAULTS)
    data.update(migrated)
    write_json(CALIBRATION_PATH, _normalize_calib(data))
    return True


def load_calibration(path: Path | None = None) -> dict:
    target = path or CALIBRATION_PATH
    if path is None:
        migrate_legacy_calibration()
    data = copy.deepcopy(_CALIB_DEFAULTS)
    raw = read_json(target, default={})
    if isinstance(raw, dict) and raw:
        data.update(_pick(raw, _CALIB_KEYS))
    return _normalize_calib(data)


def save_calibration(updates: dict, path: Path | None = None) -> dict:
    target = path or CALIBRATION_PATH
    data = load_calibration(target)
    data.update(_pick(updates, _CALIB_KEYS))
    data = _normalize_calib(data)
    write_json(target, data)
    return data
