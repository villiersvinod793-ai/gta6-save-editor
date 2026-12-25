"""GTA VI (VODKA) Clean Save Editor — local desktop UI powered by Save Garage engine (GPL-3.0)."""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import datetime
import json
import os
import shutil
import struct
import sys
import time
from pathlib import Path
from typing import Any

# When frozen with PyInstaller --onefile, read-only assets live in sys._MEIPASS
# while writable backups & hot presets must persist alongside the .exe file.
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APP_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
ENGINE_DIR = BUNDLE_DIR / "vendor" / "save-garage" / "engine"
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

import activities2  # noqa: E402
import ammo  # noqa: E402
import challenges  # noqa: E402
import consumables  # noqa: E402
import featurelib as fl  # noqa: E402
import fog  # noqa: E402
import garage  # noqa: E402
import growth  # noqa: E402
import guns  # noqa: E402
import heistprep  # noqa: E402
import itemcatalog  # noqa: E402
import items  # noqa: E402
import levels  # noqa: E402
import money  # noqa: E402
import platforms  # noqa: E402
import player  # noqa: E402
import rangerewards  # noqa: E402
import savedit  # noqa: E402
import socialposts  # noqa: E402
import storyfixes  # noqa: E402
import weapontypes  # noqa: E402
import weaponunlocks  # noqa: E402
import world  # noqa: E402
import xboxsave  # noqa: E402

DEFAULT_SAVES_DIR = Path(
    r"C:\1\GTA.6.Recomp-InsaneRamZes\Vodka\data\7952987A\saves\0009000000000001\00000000-0000-0000-0000-00007952987a"
)
KEYS_FILE = BUNDLE_DIR / "keys" / "gta6_keys.json"
BACKUPS_DIR = APP_DIR / "backups"
CONFIG_FILE = APP_DIR / "editor_config.json"
UI_FILE = BUNDLE_DIR / "ui" / "index.html"
ICON_FILE = BUNDLE_DIR / "assets" / "app.ico"
SAVE_SCID_TAIL = Path("7952987A") / "saves" / "0009000000000001" / "00000000-0000-0000-0000-00007952987a"
_SKIP_SCAN_DIRS = {
    "cache", "cache-pareto", "shaders", "shader-replace", "pipelines", "nvidia-sdk",
    "streamline", "webview", "ebwebview", "backups", "__pycache__", ".git",
    "node_modules", "temp", "logs", "xess", "dlss", "d3d12", "presets",
}


def _load_keys() -> xboxsave.Keys:
    return xboxsave.parse_keys(KEYS_FILE.read_bytes())


_TH32CS_SNAPPROCESS = 0x0000_0002
_GAME_EXE_EXACT = (
    "vodka.exe",
    "larp.exe",
    "larp-amd.exe",
    "larpcity.exe",
    "whiplash.exe",
    "victory.exe",
    "game_scarlett_master.exe",
)
_GAME_EXE_PREFIXES = ("victory", "larp", "vodka", "whiplash")


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


def _is_game_exe_name(exe_name: str) -> bool:
    low = exe_name.lower()
    if low in _GAME_EXE_EXACT:
        return True
    if not low.endswith(".exe") or "launcher" in low or "editor" in low or "修改器" in low:
        return False
    return any(low.startswith(p) for p in _GAME_EXE_PREFIXES)


def _is_game_running() -> list[str]:
    """Return unique currently running game/emulator executable names via Win32 Toolhelp32 snapshot."""
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        snap = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
        if snap == wt.HANDLE(-1).value:
            return []
        try:
            pe = _PROCESSENTRY32W()
            pe.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            ok = kernel32.Process32FirstW(snap, ctypes.byref(pe))
            found: list[str] = []
            seen: set[str] = set()
            while ok:
                exe = pe.szExeFile
                low = exe.lower()
                if low not in seen and _is_game_exe_name(exe):
                    seen.add(low)
                    found.append(exe)
                ok = kernel32.Process32NextW(snap, ctypes.byref(pe))
            return found
        finally:
            kernel32.CloseHandle(snap)
    except Exception:
        return []


def _list_version_dirs(slot_dir: Path) -> list[Path]:
    if not slot_dir.is_dir():
        return []
    return sorted(
        [d for d in slot_dir.iterdir() if d.is_dir() and d.name.startswith("v") and d.name[1:].isdigit()],
        key=lambda d: int(d.name[1:]),
    )


def _wait_for_save_quiet(vdir: Path, timeout_sec: float = 2.5) -> bool:
    """Wait briefly if the game appears to be actively writing files inside vdir."""
    deadline = time.monotonic() + timeout_sec
    last_sig = None
    while time.monotonic() < deadline:
        try:
            man = vdir / "manifest"
            if not man.is_file():
                time.sleep(0.15)
                continue
            stat_items = [(p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(vdir.iterdir()) if p.is_file()]
            age_sec = time.time() - max((ns / 1e9 for _, _, ns in stat_items), default=0.0)
            if last_sig == stat_items and age_sec >= 0.45:
                return True
            last_sig = stat_items
        except OSError:
            pass
        time.sleep(0.2)
    return last_sig is not None


def _commit_version_atomic(
    slot_dir: Path,
    base_vdir: Path,
    out_files: dict[str, bytes],
    slot_folder_name: str,
    blobs_src_vdir: Path | None = None,
) -> tuple[str, Path]:
    """Commit edited save files as a brand-new version directory v{N+1} via atomic rename.

    Never overwrites the running game's existing v<N> files in place (matches XGameSave version semantics).
    """
    vdirs_pre = _list_version_dirs(slot_dir)
    latest_pre = vdirs_pre[-1] if vdirs_pre else None
    if latest_pre is not None and latest_pre.resolve() != base_vdir.resolve():
        raise RuntimeError(
            f"检测到游戏刚写入了新版本（{base_vdir.name} → {latest_pre.name}），请先刷新或重试保存，以免覆盖最新进度！"
        )

    blobs_bytes = struct.pack("<I", 2)
    src_blobs = (blobs_src_vdir / "blobs") if blobs_src_vdir is not None else (base_vdir / "blobs")
    if src_blobs.is_file():
        try:
            blobs_bytes = src_blobs.read_bytes()
        except OSError:
            pass

    for _ in range(3):
        vdirs = _list_version_dirs(slot_dir)
        cur_max = max((int(d.name[1:]) for d in vdirs), default=0)
        next_num = cur_max + 1
        next_name = f"v{next_num}"
        final_dir = slot_dir / next_name
        tmp_dir = slot_dir / f".tmp_hot_{os.getpid()}_{time.time_ns()}"
        try:
            tmp_dir.mkdir(parents=False, exist_ok=False)
            for fname in ("0", "1", "manifest"):
                (tmp_dir / fname).write_bytes(out_files[fname])
            (tmp_dir / "blobs").write_bytes(blobs_bytes)
            # Verify staged copy before publishing
            platforms.read_version(_read_vdir_files(tmp_dir), slot_folder_name)
            try:
                os.rename(tmp_dir, final_dir)
            except FileExistsError:
                shutil.rmtree(tmp_dir, ignore_errors=True)
                continue
            # Post-commit verification
            platforms.read_version(_read_vdir_files(final_dir), slot_folder_name)
            return next_name, final_dir
        except Exception:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            raise
    raise RuntimeError("连续检测到版本目录并发写入，请稍后重试热改保存")


def _infer_launcher_tag(path: Path) -> str:
    s = str(path).lower()
    if "vodka" in s:
        return "VODKA"
    if "larp" in s:
        return "LARP"
    if "victory" in s:
        return "VIctory"
    if "whiplash" in s:
        return "Whiplash"
    if "garlic" in s:
        return "Garlic"
    return "通用存档"


def _inspect_save_container_dir(cand: Path) -> tuple[int, int, bool]:
    """Return (story_slot_count, latest_timestamp, looks_like_save_container)."""
    if not cand.is_dir():
        return 0, 0, False
    count = 0
    latest_ts = 0
    is_container = cand.name.lower() == "00000000-0000-0000-0000-00007952987a"
    try:
        for child in cand.iterdir():
            if not child.is_dir():
                continue
            if child.name.startswith(("Player~", "SettingsProfileSettings~")):
                is_container = True
            elif child.name.startswith("SARC") and _latest_version_dir(child) is not None:
                is_container = True
                count += 1
                vdir = _latest_version_dir(child)
                if vdir is not None:
                    try:
                        _, hdr = platforms.read_version(_read_vdir_files(vdir), child.name)
                        latest_ts = max(latest_ts, int(hdr.time or 0))
                    except Exception:
                        pass
    except OSError:
        return 0, 0, False
    return count, latest_ts, is_container


def _collect_candidates_under(base: Path, max_depth: int, out_dirs: set[Path], max_visited: int = 1000) -> None:
    if not base.is_dir():
        return
    queue: list[tuple[Path, int]] = [(base, 0)]
    visited_count = 0
    visited: set[Path] = set()
    while queue and visited_count < max_visited:
        cur, depth = queue.pop(0)
        try:
            resolved = cur.resolve()
        except OSError:
            continue
        if resolved in visited:
            continue
        visited.add(resolved)
        visited_count += 1

        # Fast-path standard Xbox/VIctory/VODKA/LARP container anchors
        for sub_anchor in (SAVE_SCID_TAIL, Path("saves") / "0009000000000001" / "00000000-0000-0000-0000-00007952987a"):
            p = cur / sub_anchor
            if p.is_dir():
                try:
                    out_dirs.add(p.resolve())
                except OSError:
                    pass

        # Parse launcher-config.json if present (e.g. VODKA custom dataDir)
        cfg_file = cur / "launcher-config.json"
        if cfg_file.is_file():
            try:
                cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
                data_dir = cfg.get("paths", {}).get("dataDir")
                if data_dir:
                    dp = Path(data_dir)
                    if dp.is_dir():
                        queue.append((dp, depth + 1))
            except Exception:
                pass

        # Direct check if current dir holds SARC* or save container markers
        has_container = cur.name.lower() == "00000000-0000-0000-0000-00007952987a"
        try:
            children = list(cur.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_dir():
                continue
            cname = child.name
            low = cname.lower()
            if cname.startswith(("SARC", "Player~", "SettingsProfileSettings~")):
                has_container = True
                continue
            if depth < max_depth and low not in _SKIP_SCAN_DIRS and not low.startswith("$"):
                queue.append((child, depth + 1))
        if has_container:
            out_dirs.add(resolved)


def _system_launcher_roots() -> list[Path]:
    roots: list[Path] = []
    local = os.environ.get("LOCALAPPDATA")
    roaming = os.environ.get("APPDATA")
    for env_key in ("VICTORY_DATA_DIR", "VICTORY_HOME", "LARP_DATA_DIR", "VODKA_DATA_DIR"):
        if os.environ.get(env_key):
            roots.append(Path(os.environ[env_key]))
    for base_env in (local, roaming):
        if not base_env:
            continue
        bpath = Path(base_env)
        for sub in ("victory", "larp", "larp-amd", "larpcity", "vodka", "whiplash", "garlic", "garlic-transfer"):
            roots.append(bpath / sub)
    roots.extend([APP_DIR, APP_DIR.parent])
    if DEFAULT_SAVES_DIR.is_dir():
        roots.append(DEFAULT_SAVES_DIR)
    return roots


def discover_save_dirs(picked_dir: Path | None = None) -> list[dict[str, Any]]:
    """Auto-discover GTA VI save directories under a chosen game/launcher folder and known launcher roots."""
    candidates: set[Path] = set()
    picked_scope_roots: list[Path] = []

    if picked_dir and picked_dir.is_dir():
        _collect_candidates_under(picked_dir, max_depth=6, out_dirs=candidates)
        picked_scope_roots.append(picked_dir.resolve())
        parent = picked_dir.parent
        if parent != picked_dir and parent.is_dir() and parent.parent != parent:
            _collect_candidates_under(parent, max_depth=5, out_dirs=candidates, max_visited=600)
            picked_scope_roots.append(parent.resolve())
            gp = parent.parent
            if gp != parent and gp.is_dir() and gp.parent != gp:
                for sub_name in ("Vodka", "Larp", "Launcher", "VIctory", "Whiplash", "data", "saves", "7952987A"):
                    sp = gp / sub_name
                    if sp.is_dir():
                        _collect_candidates_under(sp, max_depth=5, out_dirs=candidates, max_visited=350)

    for sys_root in _system_launcher_roots():
        if sys_root.is_dir():
            _collect_candidates_under(sys_root, max_depth=5, out_dirs=candidates, max_visited=350)
    if picked_dir is None and DEFAULT_SAVES_DIR.is_dir() and len(DEFAULT_SAVES_DIR.parents) > 5:
        bundle_root = DEFAULT_SAVES_DIR.parents[5]
        if bundle_root.parent != bundle_root and bundle_root.parent.parent != bundle_root.parent:
            _collect_candidates_under(bundle_root, max_depth=5, out_dirs=candidates, max_visited=400)

    found: list[dict[str, Any]] = []
    for cand in candidates:
        cnt, latest_ts, is_container = _inspect_save_container_dir(cand)
        if cnt == 0 and not is_container:
            continue
        from_picked = any(cand == r or r in cand.parents for r in picked_scope_roots)
        tag = _infer_launcher_tag(cand)
        en_tag = "Generic Saves" if tag == "通用存档" else tag
        time_str = _fmt_time(latest_ts)
        found.append(
            {
                "path": str(cand),
                "tag": tag,
                "enTag": en_tag,
                "slotCount": cnt,
                "latestTime": latest_ts,
                "latestTimeStr": time_str,
                "fromPicked": from_picked,
                "label": f"[{tag}] {cnt}个存档" + (f" · 最新 {time_str}" if latest_ts else "") + f" · {cand}",
                "enLabel": f"[{en_tag}] {cnt} saves" + (f" · Latest {time_str}" if latest_ts else "") + f" · {cand}",
            }
        )

    if any(d["slotCount"] > 0 for d in found):
        found = [d for d in found if d["slotCount"] > 0]
    found.sort(key=lambda d: (d["fromPicked"], d["latestTime"], d["slotCount"]), reverse=True)
    return found


def _load_saved_dir_pref() -> Path | None:
    if not CONFIG_FILE.is_file():
        return None
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        p = data.get("savesDir")
        return Path(p) if p and Path(p).is_dir() else None
    except Exception:
        return None


def _save_dir_pref(path: Path) -> None:
    try:
        CONFIG_FILE.write_text(json.dumps({"savesDir": str(path)}, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _latest_version_dir(slot_dir: Path) -> Path | None:
    vdirs = []
    for child in slot_dir.iterdir():
        if child.is_dir() and child.name.startswith("v") and child.name[1:].isdigit():
            vdirs.append((int(child.name[1:]), child))
    for _, d in sorted(vdirs, reverse=True):
        if (d / "0").is_file() and (d / "manifest").is_file():
            return d
    return None


def _read_vdir_files(vdir: Path) -> dict[str, bytes]:
    out = {}
    for name in ("0", "1", "manifest"):
        p = vdir / name
        if p.is_file():
            out[name] = p.read_bytes()
    return out


def _fmt_time(ts: int) -> str:
    if not ts:
        return "-"
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def _slot_label(slot: str, title: str, percent: float, autosave: bool, lang: str = "zh") -> str:
    if lang == "en":
        tag = "Auto" if autosave or slot == "SARC0015" else "Manual"
    else:
        tag = "自动档" if autosave or slot == "SARC0015" else "手动档"
    clean_title = title or slot
    return f"[{tag}] {slot} · {clean_title} ({percent:.2f}%)"


def _extract_temperament_stats(jsav: bytes) -> dict[str, Any]:
    """Read raw Stats rows for negative/positive temperament event counters."""
    stat_sec = savedit.section(jsav, money.SEC_STAT)
    groups, tables = savedit.stat_rows(stat_sec)
    out: dict[str, Any] = {}
    for key_name in ("numnegativetemperamentevents", "numpositivetemperamentevents"):
        th = money.joaat(key_name)
        entries: dict[str, Any] = {}
        if th in tables["base"]:
            b_idx = tables["base"].index(th)
            for gname, g in groups.items():
                for row_idx, (bi, qi, oi, val) in enumerate(zip(g["base"], g["qual"], g["owner"], g["value"])):
                    if bi == b_idx and qi == 0 and oi in (0, 1, 2):
                        who = {0: "total", 1: "lucia", 2: "jason"}[oi]
                        entries[who] = {
                            "group": gname,
                            "row": row_idx,
                            "base": bi,
                            "qual": qi,
                            "owner": oi,
                            "value": val,
                            "type": g["type"],
                        }
        out[key_name] = entries
    return out


def _extract_hidden_insights(jsav: bytes, money_info: dict[str, Any]) -> dict[str, Any]:
    """Build live hidden-value telemetry from the decoded save for the Hidden Values Guide tab."""
    stat_sec = savedit.section(jsav, money.SEC_STAT)
    featured_raw = savedit.featured(stat_sec)
    wanted_ids = {
        "overall_pct": "100% 总完成度",
        "story_pct": "剧情完成度",
        "side_tasks": "支线任务完成数",
        "overpowers_health": "生命突破上限次数 (OVERPOWERS)",
        "overpowers_stamina": "耐力突破上限次数 (OVERPOWERS)",
        "buffs_health": "生命增益次数 (BUFFS)",
        "workouts": "健身房锻炼次数",
        "meditations": "冥想次数",
        "times_wanted": "被通缉次数",
        "stars_gained": "累计获得通缉星数",
        "stars_lost": "成功甩掉通缉星数",
        "deaths": "死亡次数",
        "busted": "被逮捕次数",
        "stolen": "偷车次数",
        "earned_buckme": "BuckMe 渠道收入记录",
    }
    wanted_en = {
        "overall_pct": "100% Overall Completion",
        "story_pct": "Story Completion",
        "side_tasks": "Side Tasks Completed",
        "overpowers_health": "Health Overpowers",
        "overpowers_stamina": "Stamina Overpowers",
        "buffs_health": "Health Buffs",
        "workouts": "Gym Workouts",
        "meditations": "Meditations",
        "times_wanted": "Times Wanted",
        "stars_gained": "Total Wanted Stars Gained",
        "stars_lost": "Wanted Stars Evaded",
        "deaths": "Times Wasted",
        "busted": "Times Busted",
        "stolen": "Vehicles Stolen",
        "earned_buckme": "BuckMe Earnings Recorded",
    }
    stats_live = []
    for item in featured_raw:
        sid = item["id"]
        if sid not in wanted_ids:
            continue
        vals = {e["owner"]: e["value"] for e in item.get("entries", [])}
        stats_live.append(
            {
                "id": sid,
                "label": wanted_ids[sid],
                "enLabel": wanted_en.get(sid, sid),
                "total": vals.get(0),
                "lucia": vals.get(1),
                "jason": vals.get(2),
                "unit": item.get("unit", "count"),
            }
        )

    return {
        "statBases": money_info.get("statBases", {}),
        "statStashBase": money_info.get("statStashBase"),
        "statCash": money_info.get("statCash", []),
        "savingsLedger": money_info.get("savings"),
        "pendingLedger": money_info.get("pending_ledger"),
        "statsLive": stats_live,
    }


def _list_slot_backups(slot_name: str) -> list[dict[str, str]]:
    if not BACKUPS_DIR.is_dir():
        return []
    items = []
    prefix = f"{slot_name}_"
    for child in sorted(BACKUPS_DIR.iterdir(), reverse=True):
        if child.is_dir() and child.name.startswith(prefix):
            ts_part = child.name[len(prefix) :]
            items.append({"id": child.name, "time": ts_part, "path": str(child)})
    return items[:15]


def _apply_relationship_override(jsav: bytes, val: int, level: int | None = None) -> tuple[bytes, list[dict[str, Any]]]:
    """Raise/set Lucia & Jason relationship value (0..100) and level (0..4), expanding story caps if needed."""
    val = max(0, min(100, int(val)))
    s = fl.Save(jsav)
    t = s.text(player.CHAR)
    root = player._root(t)
    rel, _ = player._relationship(t, root)
    want_cap = max(rel["cap"], val)
    want_low = min(rel["lowerCap"], val)
    want_level = rel["level"] if level is None else max(0, min(4, int(level)))
    updates = (
        (player.K_REL_LOCKED, b"false"),
        (player.K_REL_OFF, b"false"),
        (player.K_REL_LOW, b"%d" % want_low),
        (player.K_REL_CAP, b"%d" % want_cap),
        (player.K_REL, b"%d" % val),
        (player.K_REL_LEVEL, b"%d" % want_level),
    )
    spans = []
    for k, new_tok in updates:
        ks, ke = root[k]
        if t[ks:ke] != new_tok:
            spans.append((ks, ke, new_tok))
    if not spans:
        return jsav, []
    for ks, ke, new_tok in sorted(spans, key=lambda x: -x[0]):
        t = t[:ks] + new_tok + t[ke:]
    s.set_text(player.CHAR, t)
    out = s.build()
    player.read(out)
    return out, [{"what": "world", "label": "Relationship (override)", "from": rel["value"], "to": val, "level": want_level}]


def _read_heist_summary(jsav: bytes) -> dict[str, Any]:
    """Read ScriptHeist bank/airport status plus exact Monty & charge bonus diagnostics."""
    hp = heistprep.read(jsav)
    monty_block = (0xF452267F, 0xD27A069B, 0xFA0CE8B8)
    charge_bonus = 0xA36B473F
    bank_seq: list[str] = []
    missing_monty: list[str] = []
    has_charge_a36 = False
    bank_active = False
    bank_done = False
    has_anchor_pair = False
    has_plan1 = False
    try:
        t = fl.Save(jsav).text(heistprep.SEC)
        _, recs, active = heistprep._records(t)
        bank_active = heistprep.BANK in active
        have = {(h, u) for h, u, _, _ in recs}
        bank_done = (heistprep.BANK, heistprep.COMPLETE) in have
        bank_seq = [f"{u:08x}" for h, u, _, _ in recs if h == heistprep.BANK]
        missing_monty = [f"{u:08x}" for u in monty_block if (heistprep.BANK, u) not in have]
        has_charge_a36 = (heistprep.BANK, charge_bonus) in have
        has_plan1 = (heistprep.BANK, 0x7835C38E) in have
        has_anchor_pair = (heistprep.BANK, 0x730DAB74) in have or (heistprep.BANK, 0x18B477FF) in have
    except Exception:
        pass
    return {
        "raw": hp,
        "bankActive": bank_active,
        "bankDone": bank_done,
        "bankSeq": bank_seq,
        "missingMonty": missing_monty,
        "hasChargeA36": has_charge_a36,
        "canFixMonty": bool(bank_active and not bank_done and missing_monty and has_anchor_pair),
        "canFixCharge": bool(bank_active and not bank_done and not has_charge_a36 and has_plan1),
        "canFixTowers": bool(hp.get("towers", {}).get("canRaise")),
    }


def _apply_heist_fix(jsav: bytes, opts: dict[str, Any]) -> tuple[bytes, list[dict[str, Any]]]:
    """Repair verified Chapter 3 bank heist prerequisites cleanly in ScriptHeist."""
    log: list[dict[str, Any]] = []
    cur = jsav

    def _insert_unlocks(b: bytes, insert_ids: list[int], after_id: int | None, before_id: int | None, label: str) -> bytes:
        s = fl.Save(b)
        before = s.text(heistprep.SEC)
        lst, recs, active = heistprep._records(before)
        have = {(h, u) for h, u, _, _ in recs}
        if heistprep.BANK not in active:
            raise fl.FeatureError("not_active")
        if (heistprep.BANK, heistprep.COMPLETE) in have:
            raise fl.FeatureError("heist_done")
        todo = [u for u in insert_ids if (heistprep.BANK, u) not in have and (0, u) not in have]
        if not todo:
            return b
        orders = {tuple(r[3]) for r in recs}
        if len(orders) != 1:
            raise fl.FeatureError("layout_changed")
        rkeys = list(orders.pop())

        pos_idx: int | None = None
        if after_id is not None:
            hits = [i for i, r in enumerate(recs) if (r[0], r[1]) == (heistprep.BANK, after_id)]
            if len(hits) == 1:
                pos_idx = hits[0] + 1
        if pos_idx is None and before_id is not None:
            hits = [i for i, r in enumerate(recs) if (r[0], r[1]) == (heistprep.BANK, before_id)]
            if len(hits) == 1:
                pos_idx = hits[0]
        if pos_idx is None:
            raise fl.FeatureError("layout_changed")

        if pos_idx == 0:
            raise fl.FeatureError("layout_changed")
        at = recs[pos_idx - 1][2][1]
        insert_bytes = b"".join(b"," + heistprep._rec(rkeys, heistprep.BANK, u) for u in todo)
        t = before[:at] + insert_bytes + before[at:]
        lst2, recs2, active2 = heistprep._records(t)
        want = [(h, u) for h, u, _, _ in recs[:pos_idx]] + [(heistprep.BANK, u) for u in todo] + [(h, u) for h, u, _, _ in recs[pos_idx:]]
        if [(h, u) for h, u, _, _ in recs2] != want or active2 != active or lst2 != lst:
            raise fl.FeatureError("verify_failed")
        d0, d1 = json.loads(before), json.loads(t)
        d0[heistprep.SCRIPT][fl.key(heistprep.SEC)][heistprep.INNER].pop(heistprep.K_UNLOCKS)
        d1[heistprep.SCRIPT][fl.key(heistprep.SEC)][heistprep.INNER].pop(heistprep.K_UNLOCKS)
        if d0 != d1:
            raise fl.FeatureError("verify_failed")
        s.set_text(heistprep.SEC, t)
        out = s.build()
        heistprep._others_unchanged(b, out, heistprep.SEC, t)
        log.append({"what": "heist_fix", "label": label, "added": [f"0x{u:08x}" for u in todo]})
        return out

    if opts.get("chargeBonus"):
        cur = _insert_unlocks(cur, [0xA36B473F], after_id=0x7835C38E, before_id=0x8CAFA4CA, label="Company Property 55秒炸药标记 (a36b473f)")

    if opts.get("montyFull"):
        s_tmp = fl.Save(cur)
        _, recs_tmp, _ = heistprep._records(s_tmp.text(heistprep.SEC))
        have_tmp = {(h, u) for h, u, _, _ in recs_tmp}
        monty_seq = [0xF452267F, 0xD27A069B, 0xFA0CE8B8]
        # Keep exact game order: if d27a069b exists, insert fa0ce8b8 after it; else insert missing items after 730dab74 / before 18b477ff
        missing_all = [u for u in monty_seq if (heistprep.BANK, u) not in have_tmp]
        if missing_all:
            if (heistprep.BANK, 0xF452267F) in have_tmp and (heistprep.BANK, 0xD27A069B) in have_tmp and missing_all == [0xFA0CE8B8]:
                cur = _insert_unlocks(cur, [0xFA0CE8B8], after_id=0xD27A069B, before_id=0x18B477FF, label="蒙蒂完整情报 (fa0ce8b8)")
            elif (heistprep.BANK, 0x730DAB74) in have_tmp and (heistprep.BANK, 0x18B477FF) in have_tmp and missing_all == monty_seq:
                cur = _insert_unlocks(cur, monty_seq, after_id=0x730DAB74, before_id=0x18B477FF, label="蒙蒂审讯完整 3 项情报 (f452267f/d27a069b/fa0ce8b8)")
            else:
                # Insert one by one anchored to its predecessor/successor in the official sequence
                for idx_m, uid in enumerate(monty_seq):
                    prev_id = monty_seq[idx_m - 1] if idx_m > 0 else 0x730DAB74
                    next_id = monty_seq[idx_m + 1] if idx_m + 1 < len(monty_seq) else 0x18B477FF
                    cur = _insert_unlocks(cur, [uid], after_id=prev_id, before_id=next_id, label=f"蒙蒂情报标记 (0x{uid:08x})")

    if opts.get("towers3"):
        cur, tlog = heistprep.apply(cur, {"towers": 3})
        log.extend(tlog)

    return cur, log


ACTIVITY_LABELS_ZH = {
    "shootingranges": "靶场全金牌（42 项）",
    "races": "独特竞速冠军（30 项）",
    "drones": "无人机计时挑战（42 项）",
    "videogames": "街机小游戏全通关（4 项）",
    "racechallenges": "竞速挑战金牌（10 项 · 推断）",
    "pool": "台球全对手击败（5 项 · 推断）",
    "minigolf": "迷你高尔夫全场地（2 项 · 推断）",
    "bret": "Bret 目标牌组（15 项 · 仅计数）",
}


ACTIVITY_LABELS_EN = {
    "shootingranges": "Shooting Range Golds (42)",
    "races": "Unique Race Wins (30)",
    "drones": "Drone Time Trials (42)",
    "videogames": "Arcade Minigames Cleared (4)",
    "racechallenges": "Race Challenge Golds (10 · Inferred)",
    "pool": "Pool Opponents Defeated (5 · Inferred)",
    "minigolf": "Mini-Golf Courses (2 · Inferred)",
    "bret": "Bret Target Deck (15 · Counter Only)",
}


CONSUMABLE_LABELS_ZH = {
    "adrenaline": "肾上腺素 (Adrenaline)",
    "zombix": "Zombix 止痛片",
    "cigarettes": "香烟 (Cigarettes)",
    "cigar": "Macizo 雪茄",
    "vape": "Driip 电子烟",
    "joint": "大麻卷烟 (Joint)",
    "manifestick": "活力能量棒 (Vitality Manifestick)",
    "manifestick_pure": "纯能量棒 (Pure Manifestick)",
    "coke": "可卡因小袋 (Coke Baggie)",
    "trauma_kit": "创伤急救包 (Trauma Kit)",
    "first_aid_kit": "急救包 (First Aid Kit)",
    "energy_bar": "能量棒 (Energy Bar)",
    "vet_pills": "兽用药片 (Veterinary Pills)",
    "pet_snacks": "宠物零食 x10 (Pet Snacks)",
}


VEHICLE_CLASS_ZH = {
    "Military": "军用载具",
    "Emergency": "警用 / 急救",
    "Aircraft": "飞行器",
    "Supercars": "超级跑车",
    "Sports": "跑车",
    "Muscle Cars": "肌肉车",
    "Coupes": "双门轿跑",
    "Sedans": "轿车",
    "SUVs": "SUV",
    "Pickups": "皮卡",
    "Vans": "厢式货车",
    "Bikes": "摩托车",
    "Off-Road Vehicles": "越野车",
    "Watercraft": "船只 / 水上",
    "Trucks": "重型卡车",
    "Transport Vehicles": "运输载具",
    "Utility": "工程 / 工具",
    "Industrial": "工业载具",
    "Other land vehicles": "其他陆地",
    "Trailers": "挂车 / 拖车",
    "Trains": "列车",
    "Unclassified": "未分类",
}
VEHICLE_CLASS_ORDER = [
    "Military", "Emergency", "Aircraft", "Supercars", "Sports", "Muscle Cars",
    "Coupes", "Sedans", "SUVs", "Pickups", "Vans", "Off-Road Vehicles", "Bikes",
    "Watercraft", "Trucks", "Transport Vehicles", "Utility", "Industrial",
    "Other land vehicles", "Trailers", "Trains", "Unclassified",
]


def _read_garage_summary(jsav: bytes) -> dict[str, Any]:
    """Read compact garage, property, contraband/police, military, and owned-vehicle state."""
    g = garage.read(jsav)
    raw_vehicles = g.get("vehicles") or []
    occ_map: dict[tuple[str, int], str] = {}
    for v in raw_vehicles:
        if v.get("property") is not None and v.get("spot") is not None:
            occ_map[(v["property"], int(v["spot"]))] = v.get("label") or v.get("model") or "?"

    props_out: list[dict[str, Any]] = []
    impound_count = 0
    for p in g.get("properties") or []:
        if p.get("kind") == "impound":
            impound_count += 1
            continue
        pid = p["id"]
        vspots: list[dict[str, Any]] = []
        for gcont in p.get("garages") or []:
            gn = gcont.get("garage") or "garage_01"
            ambient = bool(gcont.get("ambient"))
            try:
                cap = int(gn.rsplit("_", 1)[-1])
            except ValueError:
                cap = 1
            for idx in range(cap):
                sid = f"{pid}:ambient:{idx}" if ambient else f"{pid}:{idx}"
                occ = occ_map.get((pid, idx)) if not ambient else None
                vspots.append({
                    "id": sid,
                    "property": pid,
                    "index": idx,
                    "ambient": ambient,
                    "occupiedBy": occ,
                })
        props_out.append({
            "id": pid,
            "label": p.get("label") or pid,
            "kind": p.get("kind") or "garage",
            "owned": bool(p.get("owned")),
            "experimental": bool(p.get("experimental")),
            "sold": bool(p.get("sold")),
            "storyGiven": bool(p.get("storyGiven")),
            "spotCount": len(vspots),
            "nonAmbientSpots": sum(1 for s in vspots if not s["ambient"]),
            "virtualSpots": vspots,
        })

    cat_raw = g.get("catalogue") or []
    class_counts: dict[str, int] = {}
    cat_out: list[dict[str, Any]] = []
    slot_cars: list[dict[str, str]] = []
    for x in cat_raw:
        cls = x.get("class") or "Unclassified"
        class_counts[cls] = class_counts.get(cls, 0) + 1
        if x.get("slotCar"):
            slot_cars.append({"model": x["model"], "label": x.get("label") or x["model"]})
        cat_out.append({
            "model": x["model"],
            "name": x.get("name") or "",
            "label": x.get("label") or x["model"],
            "class": cls,
            "classZh": VEHICLE_CLASS_ZH.get(cls, cls),
            "tag": x.get("tag") or "",
            "owned": bool(x.get("owned")),
            "hasDonor": bool(x.get("donor")),
            "noRecord": bool(x.get("noRecord")),
            "callable": bool(x.get("callable")),
            "callableExp": bool(x.get("callableExp")),
            "armed": bool(x.get("armed")),
            "policeLook": bool(x.get("policeLook")),
            "policeSpec": bool(x.get("policeSpec")),
            "edition": x.get("edition") or "",
            "editionMissing": bool(x.get("editionMissing")),
            "crashWarn": bool(x.get("crashWarn")),
            "crashWarnCall": bool(x.get("crashWarnCall")),
        })
    cat_out.sort(key=lambda x: (
        VEHICLE_CLASS_ORDER.index(x["class"]) if x["class"] in VEHICLE_CLASS_ORDER else 999,
        x["label"].lower(),
    ))
    slot_cars.sort(key=lambda x: x["label"].lower())

    classes_out = [
        {"key": k, "label": VEHICLE_CLASS_ZH.get(k, k), "enLabel": k, "count": class_counts[k]}
        for k in sorted(
            class_counts.keys(),
            key=lambda c: (VEHICLE_CLASS_ORDER.index(c) if c in VEHICLE_CLASS_ORDER else 999, c),
        )
    ]

    police_out = [
        {
            "id": pl["id"],
            "model": pl["model"],
            "variant": pl.get("variant"),
            "label": pl.get("label") or pl["id"],
            "modelLabel": pl.get("modelLabel") or pl["model"],
            "group": pl.get("group") or "police",
            "slicktop": bool(pl.get("slicktop")),
            "policeSpec": bool(pl.get("policeSpec")),
            "tested": bool(pl.get("tested")),
            "experimental": bool(pl.get("experimental")),
            "unmarked": bool(pl.get("unmarked")),
        }
        for pl in (g.get("policeLooks") or [])
    ]

    vehicles_out = [
        {
            "guid": v.get("guid"),
            "key": v.get("key"),
            "model": v.get("model"),
            "label": v.get("label") or v.get("model") or "?",
            "where": v.get("where") or "",
            "storage": v.get("storage") or "",
            "property": v.get("property"),
            "spot": v.get("spot"),
            "spotId": v.get("spotId"),
            "plate": v.get("plate") or "",
            "plateEdit": bool(v.get("plateEdit")),
            "plateState": v.get("plateState") or "",
            "tracked": bool(v.get("tracked")),
            "trackerKind": v.get("trackerKind") or "",
            "trackerEdit": bool(v.get("trackerEdit")),
            "policeLook": bool(v.get("policeLook")),
            "policeSpec": bool(v.get("policeSpec")),
            "policeVariantLabel": v.get("policeVariantLabel") or "",
            "slotModel": v.get("slotModel") or "",
        }
        for v in raw_vehicles
    ]

    return {
        "problem": g.get("problem"),
        "maxVehicles": int(g.get("maxVehicles") or 40),
        "freeSpots": int(g.get("freeSpots") or 0),
        "itemsFree": g.get("itemsFree"),
        "propertiesOwned": sum(1 for p in props_out if p["owned"]),
        "impoundCount": impound_count,
        "slotDefault": g.get("slotDefault") or "",
        "slotCars": slot_cars,
        "properties": props_out,
        "spots": g.get("spots") or [],
        "classes": classes_out,
        "catalogue": cat_out,
        "policeLooks": police_out,
        "vehicles": vehicles_out,
    }


def _read_consumables_summary(jsav: bytes) -> dict[str, Any]:
    """Read Lucia & Jason pocket consumables with bilingual labels and safe vanilla/DB caps."""
    raw = consumables.read(jsav)
    for ch in raw.get("characters", []):
        for it in ch.get("consumables", []):
            en_lbl = it.get("label") or it.get("key") or it.get("id")
            it["enLabel"] = en_lbl
            it["zhLabel"] = CONSUMABLE_LABELS_ZH.get(it.get("key") or "", en_lbl)
    return raw


def _read_activities_summary(jsav: bytes) -> list[dict[str, Any]]:
    raw = activities2.read(jsav)
    out = []
    for ln in raw.get("lines", []):
        key = ln.get("key")
        conf = ln.get("confidence", "")
        out.append({
            "key": key,
            "label": ACTIVITY_LABELS_ZH.get(key, ln.get("label", key)),
            "enLabel": ACTIVITY_LABELS_EN.get(key, ln.get("label", key)),
            "counter": ln.get("counter", 0),
            "of": ln.get("of", 0),
            "percent": round(float(ln.get("percent", 0.0)), 1),
            "confidence": conf,
            "needsOk": conf in activities2.FULL_NEEDS_OK or conf == "counter_only",
            "doneLine": bool(ln.get("done_line")),
            "levels": ln.get("levels", ["full"]),
        })
    return out


WEAPON_TYPE_LABELS_ZH = {
    "pistol": "手枪",
    "revolver": "左轮",
    "smg": "冲锋枪",
    "assault_rifle": "突击步枪",
    "tactical_rifle": "战术步枪",
    "small_game_rifle": "小口径猎枪",
    "sniper_rifle": "狙击步枪",
    "shotgun": "霰弹枪",
    "machine_gun": "机枪 / LMG",
    "launcher": "发射器 / 榴弹",
    "special": "特殊武器",
    "thrown": "投掷物",
    "melee": "近战武器",
}

WEAPON_ZH_ALIASES = {
    "7115d13a": "GLR40 六管旋转榴弹炮（通常第5章解锁）",
    "1fef3cbd": "H-AT 火箭筒 / RPG（通常后期解锁）",
    "5ddf8e20": "H-AT 追踪火箭筒（仅商店旗标）",
    "9a605b86": "CompactGL 紧凑型榴弹发射器",
    "f2fb85f4": "Goodwin LMG 6 通用机枪（通常后期解锁）",
    "d1882243": "AdB M350 轻机枪",
    "9c7767fe": "Bullhead 牛头鱼叉枪",
    "cecd88ab": "Flasher 信号枪",
    "f591e1d5": "Shocker 电击枪",
    "517ab3f0": "燃烧瓶 Molotov",
    "82ace2d4": "闪光弹 Flashbang",
    "c24e18bf": "破片手雷 Frag Grenade",
    "25eae03c": "黏性炸弹 Sticky Bomb",
    "95587c52": "蒙蒂的 1922（金色限定手枪）",
    "9c1bf672": "弗朗西斯科的 LMG 6（第4章机场劫案可错过）",
    "64572c77": "吉尔的卡林加 .50（第3章 Safe Word）",
    "d6587a06": "唐尼的 H&L .38（角色限定左轮）",
    "71ce2f14": "泰隆的 W-10（角色限定微冲）",
    "50f88a6e": "唐尼的刀具（角色限定近战）",
}

REWARD_ZH_LABELS = {
    "Pocketblast DSG": "Pocketblast DSG（Griffin 靶场专属）",
    "Nightmare KZ-59": "Nightmare KZ-59（Rodgers 靶场专属）",
    "Stainless Steel": "不锈钢镀层 Stainless Steel",
    "Gold Plating": "金色镀层 Gold Plating（武器坊改金枪）",
    "Bronze Plating": "青铜镀层 Bronze Plating",
    "Triggered": "涂装 Triggered",
    "Urban Zebra": "涂装 Urban Zebra",
    "Blood Marks": "涂装 Blood Marks",
    "Underground Camo": "涂装 Underground Camo",
    "Blood Moon": "涂装 Blood Moon",
    "Griffin Range Adept": "纹身 Griffin Range Adept",
}


def _weapon_zh_name(wid: str, fallback: str) -> str:
    return WEAPON_ZH_ALIASES.get(wid.lower(), fallback)


_GUN_BASE_KITS: dict[int, list[int]] = {}
for _it in itemcatalog.ITEMS:
    if _it.get("k") == "weapon_kit" and _it.get("b"):
        _kid = int(_it["id"], 16)
        for _ghx in (_it.get("g") or []):
            _gid_k = int(_ghx, 16)
            _lst = _GUN_BASE_KITS.setdefault(_gid_k, [])
            if _kid not in _lst:
                _lst.append(_kid)


def _shop_lock_info(gid: int, found_unlocks: dict[int, Any]) -> tuple[int | None, list[int], bool]:
    """Return (gun_state, locked_base_kit_ids, is_shop_locked).
    A gun is only truly purchasable when BOTH the gun ID and its default base kit(s) have flags & 14 == 14;
    otherwise the shop displays the weapon as 'Sold Out'."""
    st = found_unlocks.get(gid)
    gun_state = int(st[2]) if st is not None else None
    locked_kits = [
        kid
        for kid in _GUN_BASE_KITS.get(gid, [])
        if kid in found_unlocks and (int(found_unlocks[kid][2]) & 14) != 14
    ]
    is_locked = (gun_state is not None and (gun_state & 14) != 14) or bool(locked_kits)
    return gun_state, locked_kits, is_locked


def _read_endings_summary(
    jsav: bytes,
    money_info: dict[str, Any],
    player_info: dict[str, Any],
    temp_info: dict[str, Any],
    heist_info: dict[str, Any],
) -> dict[str, Any]:
    """Summarize Chapters 1-5 & Finale good-ending prerequisites honestly (editable vs manual choices)."""
    s = fl.Save(jsav)
    ch = None
    try:
        ch = socialposts.chapter(s)
    except Exception:
        pass
    sfixes = {}
    try:
        sfixes = storyfixes.read(jsav)
    except Exception:
        pass

    savings_item = next((x for x in money_info.get("items", []) if x.get("kind") == "savings"), None)
    savings_val = int(savings_item["value"]) if savings_item else 0
    savings_max = int(savings_item["max"]) if savings_item else 2000000

    rel = player_info.get("relationship") or {}
    rel_val = int(rel.get("value") or 0)
    rel_lvl = int(rel.get("level") or 0)

    chars = {c.get("key"): c for c in player_info.get("characters", [])}
    lucia_prof = float(chars.get("lucia", {}).get("profile") or 0.0)
    jason_prof = float(chars.get("jason", {}).get("profile") or 0.0)
    lucia_lvl = int(chars.get("lucia", {}).get("profileLevel") or 0)
    jason_lvl = int(chars.get("jason", {}).get("profileLevel") or 0)
    neg_info = temp_info.get("numnegativetemperamentevents") or {}
    neg_l = int((neg_info.get("lucia") or {}).get("value") or 0)
    neg_j = int((neg_info.get("jason") or {}).get("value") or 0)
    irredeemable = any(
        (chars.get(k, {}).get("profileLevel") or 0) >= 4 or lucia_prof <= -999 or jason_prof <= -999
        for k in ("lucia", "jason")
    )
    # Profile level 0 = Professional (+4.0); negative events should be 0
    prof_ok = lucia_prof >= 4.0 and jason_prof >= 4.0 and neg_l == 0 and neg_j == 0
    rel_ok = rel_val >= 80 or rel_lvl >= 3
    savings_ok = savings_val >= 2000000

    # Safe Word / Gil's Kalinga .50 check for Ch.3
    has_kalinga = False
    try:
        groups, tables = savedit.stat_rows(s.text(fl.STATS))
        tb, tq = tables["base"], tables["qual"]
        for g in groups.values():
            for i in range(len(g["base"])):
                if tb[g["base"][i]] == 0xBB8D6A51 and tq[g["qual"][i]] == 0x64572C77 and g["value"][i]:
                    has_kalinga = True
                    break
            if has_kalinga:
                break
    except Exception:
        pass

    # Airport heist (Ch.4) from heistprep
    airport = next((h for h in heist_info.get("raw", {}).get("heists", []) if h.get("key") == "airport"), None)
    # Francisco's LMG 6 (Ch.4 missable) check
    has_francisco = False
    try:
        found_u, _ = weaponunlocks._lists(s)
        st_f = found_u.get(0x9C1BF672)
        has_francisco = bool(st_f and st_f[2] == 15)
    except Exception:
        pass

    raul_fix = next((f for f in sfixes.get("fixes", []) if f.get("key") == "raulCall"), None)

    return {
        "chapter": list(ch) if ch else None,
        "finale": {
            "savings": savings_val,
            "savingsMax": savings_max,
            "savingsOk": savings_ok,
            "relValue": rel_val,
            "relLevel": rel_lvl,
            "relOk": rel_ok,
            "luciaProfile": lucia_prof,
            "jasonProfile": jason_prof,
            "luciaProfileLevel": lucia_lvl,
            "jasonProfileLevel": jason_lvl,
            "negLucia": neg_l,
            "negJason": neg_j,
            "profOk": prof_ok,
            "irredeemableRisk": bool(irredeemable and (lucia_lvl >= 4 or jason_lvl >= 4)),
            "allMetricsOk": bool(savings_ok and rel_ok and prof_ok),
        },
        "ch3": {
            "hasSafeWordUnlocks": ("82a7d7b1" in heist_info.get("bankSeq", [])) and ("730dab74" in heist_info.get("bankSeq", [])),
            "hasKalinga": has_kalinga,
        },
        "ch4": {
            "airport": airport,
            "hasFrancisco": has_francisco,
            "raulFix": raul_fix,
        },
        "storyFixes": sfixes,
    }


def _read_weapons_summary(jsav: bytes) -> dict[str, Any]:
    """Read categorized weapons, standout/reward weapons, variants, range rewards, ammo, and shop lock states."""
    s = fl.Save(jsav)
    try:
        found_unlocks, _ = weaponunlocks._lists(s)
    except Exception:
        found_unlocks = {}

    gr = guns.read(jsav)
    chars_by_key = {c["key"]: c for c in gr.get("characters", [])}
    lucia = chars_by_key.get("lucia", {})
    jason = chars_by_key.get("jason", {})

    base_map: dict[str, dict[str, Any]] = {}
    for who, cdata in (("lucia", lucia), ("jason", jason)):
        for bucket, owned_flag, exp_flag in (
            ("offered", False, False),
            ("owned", True, False),
            ("experimental", False, True),
            ("experimentalOwned", True, True),
            ("copyable", False, True),
        ):
            for w in cdata.get(bucket, []):
                wid = w["id"].lower()
                ent = base_map.get(wid)
                if ent is None:
                    gid = int(wid, 16)
                    shop_state, locked_kits, is_shop_locked = _shop_lock_info(gid, found_unlocks)
                    tp = w.get("type") or (weapontypes.WEAPONS.get(gid, ("special", "", ""))[0])
                    ent = {
                        "id": wid,
                        "name": w.get("name"),
                        "label": _weapon_zh_name(wid, w.get("label") or wid),
                        "enLabel": w.get("label") or wid,
                        "type": tp,
                        "typeLabel": WEAPON_TYPE_LABELS_ZH.get(tp, tp),
                        "enTypeLabel": weapontypes.TYPES.get(tp, (tp,))[0],
                        "luciaBucket": None,
                        "jasonBucket": None,
                        "luciaOwned": False,
                        "jasonOwned": False,
                        "experimental": bool(exp_flag),
                        "thrown": bool(w.get("thrown")),
                        "ammo": w.get("ammo"),
                        "shopState": shop_state,
                        "shopKnown": shop_state is not None,
                        "shopLocked": is_shop_locked,
                        "shopBaseKitLocked": [f"{k:08x}" for k in locked_kits],
                    }
                    base_map[wid] = ent
                if who == "lucia":
                    if not ent["luciaOwned"]:
                        ent["luciaBucket"] = bucket
                    ent["luciaOwned"] = ent["luciaOwned"] or owned_flag
                else:
                    if not ent["jasonOwned"]:
                        ent["jasonBucket"] = bucket
                    ent["jasonOwned"] = ent["jasonOwned"] or owned_flag
                if not exp_flag:
                    ent["experimental"] = False

    base_list = sorted(base_map.values(), key=lambda x: (x["type"], x["enLabel"].lower(), x["id"]))

    # Any additional guns whose gun ID or default base kit lacks flags 14 in weapontypes.WEAPONS
    shop_only_locked = []
    for gid, (tp, kind, lname) in sorted(weapontypes.WEAPONS.items(), key=lambda kv: (kv[1][0], kv[1][2] or str(kv[0]))):
        wid = f"{gid:08x}"
        state_val, locked_kits, is_shop_locked = _shop_lock_info(gid, found_unlocks)
        if state_val is None:
            continue
        if is_shop_locked and (lname or wid in WEAPON_ZH_ALIASES):
            if wid not in base_map:
                shop_only_locked.append({
                    "id": wid,
                    "label": _weapon_zh_name(wid, lname or kind or wid),
                    "enLabel": lname or kind or wid,
                    "type": tp,
                    "typeLabel": WEAPON_TYPE_LABELS_ZH.get(tp, tp),
                    "enTypeLabel": weapontypes.TYPES.get(tp, (tp,))[0],
                    "shopState": state_val,
                    "shopBaseKitLocked": [f"{k:08x}" for k in locked_kits],
                })

    standouts = []
    for w in gr.get("standoutList", {}).get("weapons", []):
        wid = w["id"].lower()
        tp = w.get("type") or "special"
        standouts.append({
            "id": wid,
            "label": _weapon_zh_name(wid, w.get("label") or wid),
            "enLabel": w.get("label") or wid,
            "gun": w.get("gun"),
            "gunLabel": w.get("gunLabel"),
            "gunName": w.get("name"),
            "type": tp,
            "typeLabel": WEAPON_TYPE_LABELS_ZH.get(tp, tp),
            "enTypeLabel": weapontypes.TYPES.get(tp, (tp,))[0],
            "story": bool(w.get("story")),
            "edition": bool(w.get("edition")),
            "ways": w.get("ways") or [],
            "way": w.get("way"),
            "state": w.get("state"),
            "has": w.get("has") or [],
            "needs": w.get("needs") or [],
            "withGun": w.get("withGun") or [],
        })

    # Character/story/edition variants (Monty's 1922, Francisco's LMG 6, Donnie's H&L .38, etc.)
    var_map: dict[str, dict[str, Any]] = {}
    for who, cdata in (("lucia", lucia), ("jason", jason)):
        for v in cdata.get("variants", []):
            vid = v["id"].lower()
            ent = var_map.get(vid)
            if ent is None:
                gid = int(vid, 16)
                st = found_unlocks.get(gid)
                tp = v.get("type") or "special"
                ent = {
                    "id": vid,
                    "label": _weapon_zh_name(vid, v.get("label") or vid),
                    "enLabel": v.get("label") or vid,
                    "gun": v.get("gun"),
                    "gunLabel": v.get("gunLabel"),
                    "gunName": v.get("name"),
                    "type": tp,
                    "typeLabel": WEAPON_TYPE_LABELS_ZH.get(tp, tp),
                    "enTypeLabel": weapontypes.TYPES.get(tp, (tp,))[0],
                    "story": bool(v.get("story")),
                    "edition": bool(v.get("edition")),
                    "ps5Tested": bool(v.get("ps5Tested")),
                    "hasGunLucia": False,
                    "hasGunJason": False,
                    "luciaOffered": False,
                    "jasonOffered": False,
                    "shopState": int(st[2]) if st is not None else None,
                }
                var_map[vid] = ent
            if who == "lucia":
                ent["luciaOffered"] = True
                ent["hasGunLucia"] = bool(v.get("hasGun"))
            else:
                ent["jasonOffered"] = True
                ent["hasGunJason"] = bool(v.get("hasGun"))
    variants = sorted(var_map.values(), key=lambda x: (not x["story"], x["type"], x["enLabel"].lower()))

    rr = rangerewards.read(jsav)
    rr_items = [
        {
            "id": r["id"],
            "name": REWARD_ZH_LABELS.get(r["name"] or "", r["name"] or "未命名纹身"),
            "enName": r["name"] or "Unnamed Tattoo",
            "kind": r["kind"],
            "given": bool(r["given"]),
        }
        for r in rr.get("rewards", [])
    ]

    am = ammo.read(jsav)
    ammo_missing = {
        c["key"]: len(c.get("missing") or [])
        for c in am.get("characters", [])
    }

    return {
        "categories": [
            {"key": k, "label": WEAPON_TYPE_LABELS_ZH.get(k, v[0]), "enLabel": v[0]}
            for k, v in weapontypes.TYPES.items()
        ],
        "baseWeapons": base_list,
        "shopOnlyLocked": shop_only_locked,
        "standouts": standouts,
        "standoutOwnedCount": int(gr.get("standoutList", {}).get("owned") or 0),
        "variants": variants,
        "rangeRewards": {
            "gold": int(rr.get("gold") or 0),
            "courses": int(rr.get("courses") or 42),
            "given": int(rr.get("given") or 0),
            "total": int(rr.get("total") or 12),
            "problem": rr.get("problem"),
            "items": rr_items,
        },
        "ammoMissing": ammo_missing,
        "itemsFree": {
            "lucia": lucia.get("itemsFree"),
            "jason": jason.get("itemsFree"),
        },
    }


def _apply_shop_unlocks(jsav: bytes, shop_ids: list[str]) -> tuple[bytes, list[dict[str, Any]]]:
    """Set UF_VISIBLE|UF_UNLOCKED|UF_PURCHASABLE (14) on listed gun unlock IDs AND their default base kits
    in 6df5d2cf / 7f587594. Without unlocking the base kit too, the shop renders the weapon as 'Sold Out'."""
    clean_ids: list[int] = []
    base_kit_ids: set[int] = set()
    for raw in shop_ids:
        s_hex = str(raw).lower().removeprefix("0x")
        if len(s_hex) == 8:
            try:
                val = int(s_hex, 16)
                if val not in clean_ids:
                    clean_ids.append(val)
                for kid in _GUN_BASE_KITS.get(val, []):
                    base_kit_ids.add(kid)
                    if kid not in clean_ids:
                        clean_ids.append(kid)
            except ValueError:
                pass
    if not clean_ids:
        return jsav, []

    s = fl.Save(jsav)
    blocks = rangerewards._blocks(s)
    where = {u: (blk, i) for blk, (_, ids, _) in blocks.items() for i, u in enumerate(ids)}
    new_blocks = {blk: (n, list(ids), list(st)) for blk, (n, ids, st) in blocks.items()}
    raised: list[str] = []
    raised_kits: list[str] = []
    unlisted: list[str] = []
    for u in clean_ids:
        loc = where.get(u)
        if loc is None:
            if u not in base_kit_ids:
                unlisted.append(f"0x{u:08x}")
            continue
        blk, i = loc
        old = new_blocks[blk][2][i]
        if (old & 14) != 14:
            new_blocks[blk][2][i] = old | 14
            entry = f"0x{u:08x}({old}->{old | 14})"
            raised.append(entry)
            if u in base_kit_ids:
                raised_kits.append(entry)

    changed = {blk: v for blk, v in new_blocks.items() if v[2] != blocks[blk][2]}
    if not changed:
        return jsav, []

    expect = rangerewards._write_lists(s, changed)
    out = s.build()
    challenges._verify(jsav, out, expect)
    gun_cnt = len(raised) - len(raised_kits)
    lbl = f"解锁武器商店购买标记 (武器 {gun_cnt} / 默认基础套件 {len(raised_kits)})"
    if unlisted:
        lbl += f" [未列于清单: {len(unlisted)}]"
    return out, [{"what": "shop_unlock", "label": lbl, "raised": raised, "raisedBaseKits": raised_kits, "unlisted": unlisted}]


def _apply_weapons_edit(jsav: bytes, opts: dict[str, Any]) -> tuple[bytes, list[dict[str, Any]]]:
    """Safely add selected base guns, variants, standout weapons, ammo, range gold rewards, and shop unlocks."""
    cur = jsav
    log: list[dict[str, Any]] = []
    target_chars = [c for c in (opts.get("targets") or ["lucia", "jason"]) if c in ("lucia", "jason")]
    if not target_chars:
        target_chars = ["lucia", "jason"]

    base_ids = [str(x).lower().removeprefix("0x") for x in (opts.get("baseIds") or [])]
    variant_ids = [str(x).lower().removeprefix("0x") for x in (opts.get("variantIds") or [])]
    standout_ids = [str(x).lower().removeprefix("0x") for x in (opts.get("standoutIds") or [])]
    shop_ids = [str(x).lower().removeprefix("0x") for x in (opts.get("shopIds") or [])]
    unlock_all_shop = bool(opts.get("unlockAllShopLocked"))
    fill_ammo = bool(opts.get("fillAmmo"))
    unlock_range_rewards = bool(opts.get("unlockRangeRewards"))
    also_shop_for_selected = bool(opts.get("alsoUnlockShop"))

    # Inspect current gun state to route IDs accurately to offered/experimental/copy and auto-add missing base guns
    gr = guns.read(cur)
    chars_info = {c["key"]: c for c in gr.get("characters", [])}
    standout_by_id = {w["id"].lower(): w for w in gr.get("standoutList", {}).get("weapons", [])}
    variant_meta: dict[str, dict[str, Any]] = {}
    for who in ("lucia", "jason"):
        for v in chars_info.get(who, {}).get("variants", []):
            vid = v["id"].lower()
            vm = variant_meta.setdefault(vid, {"gun": v.get("gun"), "who": set(), "hasGun": set()})
            vm["who"].add(who)
            if v.get("hasGun"):
                vm["hasGun"].add(who)

    gun_choice: dict[str, Any] = {}
    ver_map: dict[str, list[str]] = {}
    exp_map: dict[str, list[str]] = {}
    copy_map: dict[str, list[str]] = {}

    def _queue_base_gun(who: str, wid: str) -> None:
        ci = chars_info.get(who, {})
        ver_ids = {w["id"].lower() for w in ci.get("offered", [])}
        exp_ids = {w["id"].lower() for w in ci.get("experimental", [])}
        cpy_ids = {w["id"].lower() for w in ci.get("copyable", [])}
        if wid in ver_ids:
            lst = ver_map.setdefault(who, [])
            if wid not in lst:
                lst.append(wid)
        elif wid in exp_ids:
            lst = exp_map.setdefault(who, [])
            if wid not in lst:
                lst.append(wid)
        elif wid in cpy_ids:
            lst = copy_map.setdefault(who, [])
            if wid not in lst:
                lst.append(wid)

    for wid in base_ids:
        for who in target_chars:
            _queue_base_gun(who, wid)

    # Auto-add missing parent base gun for selected variants / standout kits
    for vid in variant_ids:
        vm = variant_meta.get(vid)
        if vm and vm.get("gun"):
            gid = str(vm["gun"]).lower()
            for who in target_chars:
                if who in vm["who"] and who not in vm["hasGun"]:
                    _queue_base_gun(who, gid)
    for sid in standout_ids:
        sw = standout_by_id.get(sid)
        if sw and sw.get("gun"):
            gid = str(sw["gun"]).lower()
            for who in target_chars:
                if who not in sw.get("withGun", []):
                    _queue_base_gun(who, gid)

    for who, lst in ver_map.items():
        gun_choice[who] = lst
    if exp_map:
        gun_choice["experimental"] = exp_map
    if copy_map:
        gun_choice["copy"] = copy_map

    # Standout weapons: route via pickup standout if supported cleanly, else legendary per target
    leg_map: dict[str, list[str]] = {}
    st_pickup: list[str] = []
    for sid in standout_ids:
        sw = standout_by_id.get(sid)
        if not sw:
            continue
        ways = sw.get("ways") or []
        if set(target_chars) == {"lucia", "jason"} and "both" in ways:
            for who in ("lucia", "jason"):
                leg_map.setdefault(who, []).append(sid)
        elif len(target_chars) == 1 and target_chars[0] in ways:
            leg_map.setdefault(target_chars[0], []).append(sid)
        elif "pickup" in ways or sw.get("state") == "needs_gun":
            st_pickup.append(sid)
        else:
            for who in target_chars:
                if who in ways:
                    leg_map.setdefault(who, []).append(sid)

    if leg_map:
        gun_choice["legendary"] = leg_map
    if st_pickup:
        gun_choice["standout"] = st_pickup

    if gun_choice:
        if any(ver_map.values()) or exp_map or copy_map or leg_map or st_pickup:
            gun_choice["discover"] = True
        cur, glog = guns.apply(cur, gun_choice)
        log.extend(glog)

    # Apply character/story/edition variants (Monty's 1922, Francisco's LMG 6, etc.) via items.apply
    if variant_ids:
        add_entries = []
        # Re-read variant_meta on updated save so newly added base guns count
        gr2 = guns.read(cur)
        c2 = {c["key"]: c for c in gr2.get("characters", [])}
        for vid in variant_ids:
            for who in target_chars:
                vrow = next((v for v in c2.get(who, {}).get("variants", []) if v["id"].lower() == vid), None)
                if vrow is not None and vrow.get("hasGun"):
                    add_entries.append({"owner": who, "item": vid, "gun": vrow["gun"]})
        if add_entries:
            cur, ilog = items.apply(cur, {"add": add_entries})
            log.extend(ilog)

    # Optional ammo fill (standard + special ammo like grenade launcher / RPG / speargun / flare / stun)
    if fill_ammo:
        am_choice = {who: "all" for who in target_chars}
        cur, amlog = ammo.apply(cur, am_choice)
        log.extend(amlog)

    # Optional shooting range 42 golds + all 12 rewards (includes Gold Plating / Pocketblast DSG / Nightmare KZ-59)
    if unlock_range_rewards:
        rr_now = rangerewards.read(cur)
        if rr_now.get("gold", 0) < rr_now.get("courses", 42):
            cur, ralog = activities2.apply(cur, {"lines": ["shootingranges"], "level": "full", "unverified_ok": False})
            log.extend(ralog)
        rr_after = rangerewards.read(cur)
        if rr_after.get("canGive"):
            cur, rlog = rangerewards.apply(cur, {"experimental": True, "give": "all"})
            log.extend(rlog)

    # Shop unlocks (0 -> 14: UF_VISIBLE | UF_UNLOCKED | UF_PURCHASABLE)
    all_shop_targets: list[str] = list(shop_ids)
    if also_shop_for_selected:
        for wid in base_ids:
            if wid not in all_shop_targets:
                all_shop_targets.append(wid)
        for vid in variant_ids:
            if vid not in all_shop_targets:
                all_shop_targets.append(vid)
    if unlock_all_shop:
        s_tmp = fl.Save(cur)
        try:
            fu, _ = weaponunlocks._lists(s_tmp)
            for gid in weapontypes.WEAPONS:
                _, _, is_locked = _shop_lock_info(gid, fu)
                if is_locked:
                    wh = f"{gid:08x}"
                    if wh not in all_shop_targets:
                        all_shop_targets.append(wh)
        except Exception:
            pass
    if all_shop_targets:
        cur, slog = _apply_shop_unlocks(cur, all_shop_targets)
        log.extend(slog)

    return cur, log


def _apply_story_fixes(jsav: bytes, opts: dict[str, Any]) -> tuple[bytes, list[dict[str, Any]]]:
    if not opts.get("raulCall"):
        return jsav, []
    return storyfixes.apply(jsav, {"raulCall": True})


class EditorAPI:
    def __init__(self, initial_dir: Path | None = None) -> None:
        self.keys = _load_keys()
        self.discovered_dirs: list[dict[str, Any]] = []
        pref_dir = _load_saved_dir_pref()
        if initial_dir and initial_dir.is_dir():
            self.saves_dir = initial_dir
        elif pref_dir:
            self.saves_dir = pref_dir
            self.discovered_dirs = discover_save_dirs()
        else:
            self.discovered_dirs = discover_save_dirs()
            if self.discovered_dirs and self.discovered_dirs[0]["slotCount"] > 0:
                self.saves_dir = Path(self.discovered_dirs[0]["path"])
            else:
                self.saves_dir = DEFAULT_SAVES_DIR
        self._window = None

    def attach_window(self, window: Any) -> None:
        self._window = window

    def get_game_status(self, slot_dir_str: str | None = None) -> dict[str, Any]:
        """Lightweight live poll for running game process and latest slot version folder."""
        running = _is_game_running()
        latest_ver = None
        if slot_dir_str:
            p = Path(slot_dir_str)
            vd = _latest_version_dir(p)
            latest_ver = vd.name if vd is not None else None
        return {
            "ok": True,
            "gameRunning": running,
            "latestVersion": latest_ver,
        }

    def pick_saves_dir(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "窗口未就绪"}
        import webview

        chosen = self._window.create_file_dialog(
            webview.FOLDER_DIALOG,
            directory=str(self.saves_dir) if self.saves_dir.exists() else "",
        )
        if not chosen:
            return {"ok": False, "cancelled": True}
        new_dir = Path(chosen[0])
        if not new_dir.is_dir():
            return {"ok": False, "error": "所选路径不是有效文件夹"}
        return self.auto_detect_saves(str(new_dir))

    def auto_detect_saves(self, root_dir_str: str | None = None) -> dict[str, Any]:
        """Auto-discover GTA VI save directories from any game, launcher, or saves folder."""
        root = Path(root_dir_str) if root_dir_str else None
        found = discover_save_dirs(root)
        self.discovered_dirs = found
        if not found:
            if root and root.is_dir():
                self.saves_dir = root
            res = self.list_slots()
            res["autoDetected"] = False
            res["warning"] = (
                f"在「{root_dir_str or '常用启动器目录'}」及关联启动器目录下未找到 GTA VI 存档（SARC*），"
                "请确认游戏已经至少保存过一次，或尝试选择启动器根目录。"
            )
            return res

        best = found[0]
        self.saves_dir = Path(best["path"])
        _save_dir_pref(self.saves_dir)
        res = self.list_slots()
        res["autoDetected"] = True
        res["detectedTag"] = best["tag"]
        res["detectedCount"] = best["slotCount"]
        if best["slotCount"] == 0:
            res["warning"] = f"已识别到 [{best['tag']}] 存档容器目录，但目前还没有故事存档，请先进入游戏保存一次。"
        return res

    def list_slots(self, custom_dir: str | None = None) -> dict[str, Any]:
        if custom_dir:
            cand = Path(custom_dir)
            if not cand.is_dir():
                return {"ok": False, "error": f"目录不存在: {custom_dir}"}
            self.saves_dir = cand
            _save_dir_pref(cand)

        if not self.discovered_dirs:
            self.discovered_dirs = discover_save_dirs(self.saves_dir if self.saves_dir.is_dir() else None)

        running = _is_game_running()
        if not self.saves_dir.is_dir():
            return {
                "ok": True,
                "savesDir": str(self.saves_dir),
                "slots": [],
                "discoveredDirs": self.discovered_dirs,
                "gameRunning": running,
                "warning": "未找到默认存档目录，请点击「选择游戏/启动器文件夹」自动识别存档位置。",
            }

        slots = []
        for child in sorted(self.saves_dir.iterdir()):
            if not child.is_dir() or not child.name.startswith("SARC"):
                continue
            vdir = _latest_version_dir(child)
            if vdir is None:
                continue
            try:
                files = _read_vdir_files(vdir)
                _, h = platforms.read_version(files, child.name)
                slots.append(
                    {
                        "id": h.slot,
                        "folderName": child.name,
                        "slotDir": str(child),
                        "versionDir": str(vdir),
                        "version": vdir.name,
                        "title": h.title,
                        "percent": round(float(h.percent), 2),
                        "time": h.time,
                        "timeStr": _fmt_time(h.time),
                        "autosave": bool(h.autosave) or h.slot == "SARC0015",
                        "label": _slot_label(h.slot, h.title, float(h.percent), bool(h.autosave), "zh"),
                        "enLabel": _slot_label(h.slot, h.title, float(h.percent), bool(h.autosave), "en"),
                    }
                )
            except Exception as exc:
                slots.append(
                    {
                        "id": child.name[:8],
                        "folderName": child.name,
                        "slotDir": str(child),
                        "versionDir": str(vdir),
                        "version": vdir.name,
                        "error": str(exc),
                        "label": f"[异常] {child.name}",
                        "enLabel": f"[Error] {child.name}",
                    }
                )

        slots.sort(key=lambda s: s.get("time", 0), reverse=True)
        return {
            "ok": True,
            "savesDir": str(self.saves_dir),
            "slots": slots,
            "discoveredDirs": self.discovered_dirs,
            "gameRunning": running,
        }

    def read_slot(self, slot_dir_str: str) -> dict[str, Any]:
        slot_dir = Path(slot_dir_str)
        vdir = _latest_version_dir(slot_dir)
        if vdir is None:
            return {"ok": False, "error": f"找不到有效存档版本: {slot_dir}"}

        files = _read_vdir_files(vdir)
        asav, h = platforms.read_version(files, slot_dir.name)
        jsav, _ = xboxsave.decode(asav, self.keys)

        money_info = money.scan(jsav)
        money_clean = {k: v for k, v in money_info.items() if k != "stats"}
        world_info = world.read(jsav)
        player_info = player.read(jsav)
        levels_info = levels.read(jsav)
        growth_info = growth.read(jsav)
        ammo_info = ammo.read(jsav)
        consumables_info = _read_consumables_summary(jsav)
        fog_info = fog.read(jsav)
        fog_summary = {k: v for k, v in fog_info.items() if k != "namedRegions"}
        hidden_info = _extract_hidden_insights(jsav, money_info)
        temperament_info = _extract_temperament_stats(jsav)
        heist_info = _read_heist_summary(jsav)
        activities_info = _read_activities_summary(jsav)
        endings_info = _read_endings_summary(jsav, money_clean, player_info, temperament_info, heist_info)
        weapons_info = _read_weapons_summary(jsav)
        garage_info = _read_garage_summary(jsav)

        return {
            "ok": True,
            "gameRunning": _is_game_running(),
            "meta": {
                "slot": h.slot,
                "folderName": slot_dir.name,
                "slotDir": str(slot_dir),
                "versionDir": str(vdir),
                "version": vdir.name,
                "title": h.title,
                "percent": round(float(h.percent), 2),
                "time": h.time,
                "timeStr": _fmt_time(h.time),
                "autosave": bool(h.autosave) or h.slot == "SARC0015",
                "asavSize": len(asav),
                "jsavSize": len(jsav),
            },
            "money": money_clean,
            "world": world_info,
            "player": player_info,
            "levels": levels_info,
            "growth": growth_info,
            "ammo": ammo_info,
            "consumables": consumables_info,
            "fog": fog_summary,
            "hidden": hidden_info,
            "temperament": temperament_info,
            "heistPrep": heist_info,
            "activities": activities_info,
            "endings": endings_info,
            "weapons": weapons_info,
            "garage": garage_info,
            "backups": _list_slot_backups(h.slot),
        }

    def _backup_vdir(self, slot_name: str, vdir: Path) -> Path:
        BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = BACKUPS_DIR / f"{slot_name}_{stamp}"
        idx = 1
        while dest.exists():
            dest = BACKUPS_DIR / f"{slot_name}_{stamp}_{idx}"
            idx += 1
        target_sub = dest / vdir.name
        target_sub.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(vdir, target_sub)
        return dest

    def apply_edits(self, payload: dict[str, Any], dry_run: bool = False) -> dict[str, Any]:
        running = _is_game_running()
        use_hot_commit = bool(running) or bool(payload.get("hotSave", True))

        slot_dir = Path(payload["slotDir"])
        vdir = _latest_version_dir(slot_dir)
        if vdir is None:
            return {"ok": False, "error": "存档目录无效"}

        if not dry_run and running:
            _wait_for_save_quiet(vdir)
            vdir = _latest_version_dir(slot_dir) or vdir

        files = _read_vdir_files(vdir)
        raw_asav, h = platforms.read_version(files, slot_dir.name)
        jsav, _ = xboxsave.decode(raw_asav, self.keys)

        edits = dict(payload.get("edits") or {})
        rel_override = edits.pop("relationshipOverride", None)
        heist_fix = edits.pop("heistFix", None)
        story_fixes = edits.pop("storyFixes", None)
        activities_gold = edits.pop("activitiesGold", None)
        weapons_edit = edits.pop("weaponsEdit", None)
        if not edits and not rel_override and not heist_fix and not story_fixes and not activities_gold and not weapons_edit:
            return {"ok": False, "error": "没有需要保存的修改项"}

        try:
            new_jsav, log = (jsav, [])
            if edits:
                new_jsav, log = savedit.apply(new_jsav, edits)
            if heist_fix:
                new_jsav, hlog = _apply_heist_fix(new_jsav, heist_fix)
                log = log + hlog
            if story_fixes:
                new_jsav, sflog = _apply_story_fixes(new_jsav, story_fixes)
                log = log + sflog
            if activities_gold:
                line_keys = list(activities_gold.get("lines") or [])
                if line_keys:
                    new_jsav, alog = activities2.apply(
                        new_jsav,
                        {
                            "lines": line_keys,
                            "level": "full",
                            "unverified_ok": bool(activities_gold.get("includeUnverified", False)),
                        },
                    )
                    log = log + alog
            if rel_override:
                new_jsav, rlog = _apply_relationship_override(
                    new_jsav,
                    int(rel_override["value"]),
                    rel_override.get("level"),
                )
                log = log + rlog
            if weapons_edit:
                new_jsav, wlog = _apply_weapons_edit(new_jsav, weapons_edit)
                log = log + wlog
        except Exception as exc:
            return {"ok": False, "error": f"修改验证未通过: {exc}"}

        if not log:
            return {"ok": True, "noChange": True, "log": [], "message": "数值与当前存档一致，未做改动"}

        asav = platforms.make_asav(new_jsav, self.keys, h.slot, version=xboxsave.XBOX, container=raw_asav)
        if payload.get("bumpTime", True):
            asav = platforms.newest(asav, new_jsav, self.keys)
        out_files = platforms.slot_files(asav)

        # Verify in memory before touching disk
        ver_asav, ver_h = platforms.read_version(out_files, slot_dir.name)
        ver_jsav, _ = xboxsave.decode(ver_asav, self.keys)
        if ver_jsav != new_jsav:
            return {"ok": False, "error": "重签名回读校验失败，未写入磁盘"}

        backup_path = None
        new_version = vdir.name
        prev_version = vdir.name
        if not dry_run:
            backup_path = self._backup_vdir(h.slot, vdir)
            try:
                if use_hot_commit:
                    new_version, _ = _commit_version_atomic(
                        slot_dir=slot_dir,
                        base_vdir=vdir,
                        out_files=out_files,
                        slot_folder_name=slot_dir.name,
                        blobs_src_vdir=vdir,
                    )
                else:
                    for fname in ("0", "1", "manifest"):
                        (vdir / fname).write_bytes(out_files[fname])
                    disk_files = _read_vdir_files(vdir)
                    platforms.read_version(disk_files, slot_dir.name)
            except Exception as exc:
                return {"ok": False, "error": f"写入失败（已保留备份 {backup_path.name}）: {exc}"}

        fresh = self.read_slot(str(slot_dir)) if not dry_run else None
        is_auto = bool(h.autosave) or h.slot == "SARC0015"
        return {
            "ok": True,
            "dryRun": dry_run,
            "hotMode": bool(use_hot_commit),
            "gameRunning": running,
            "isAutosave": is_auto,
            "prevVersion": prev_version,
            "newVersion": new_version,
            "backupPath": str(backup_path) if backup_path else None,
            "log": log,
            "verifiedTime": _fmt_time(ver_h.time),
            "state": fresh,
        }

    def restore_backup(self, slot_dir_str: str, backup_id: str) -> dict[str, Any]:
        running = _is_game_running()
        slot_dir = Path(slot_dir_str)
        vdir = _latest_version_dir(slot_dir)
        broot = BACKUPS_DIR / backup_id
        if not broot.is_dir():
            return {"ok": False, "error": f"备份不存在: {backup_id}"}
        b_vdir = _latest_version_dir(broot)
        if b_vdir is None or vdir is None:
            return {"ok": False, "error": "备份目录缺少有效的存档版本文件"}

        b_files = _read_vdir_files(b_vdir)
        _, bh = platforms.read_version(b_files, slot_dir.name)
        backup_cur = self._backup_vdir(bh.slot, vdir)
        new_version = vdir.name
        if running:
            _wait_for_save_quiet(vdir)
            vdir = _latest_version_dir(slot_dir) or vdir
            try:
                new_version, _ = _commit_version_atomic(
                    slot_dir=slot_dir,
                    base_vdir=vdir,
                    out_files=b_files,
                    slot_folder_name=slot_dir.name,
                    blobs_src_vdir=b_vdir,
                )
            except Exception as exc:
                return {"ok": False, "error": f"热还原失败（已备份当前档 {backup_cur.name}）: {exc}"}
        else:
            for item in b_vdir.iterdir():
                if item.is_file():
                    shutil.copy2(item, vdir / item.name)
            platforms.read_version(_read_vdir_files(vdir), slot_dir.name)
        return {
            "ok": True,
            "hotMode": bool(running),
            "newVersion": new_version,
            "restored": backup_id,
            "state": self.read_slot(str(slot_dir)),
        }


def _run_headless_test(out_path: str | None = None) -> int:
    api = EditorAPI()
    listed = api.list_slots()
    report: dict[str, Any] = {
        "bundleDir": str(BUNDLE_DIR),
        "appDir": str(APP_DIR),
        "uiExists": UI_FILE.is_file(),
        "keysExists": KEYS_FILE.is_file(),
        "iconExists": ICON_FILE.is_file(),
        "listOk": listed["ok"],
        "slotCount": len(listed.get("slots", [])),
        "discoveredDirs": [{"tag": d["tag"], "slotCount": d["slotCount"]} for d in listed.get("discoveredDirs", [])],
    }
    if not listed.get("slots"):
        if out_path:
            Path(out_path).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        if sys.stdout:
            print("list_slots ok:", listed["ok"], "count:", 0)
        return 1
    first = listed["slots"][0]
    state = api.read_slot(first["slotDir"])
    report["readSlotOk"] = state["ok"]
    report["slot"] = state["meta"]["slot"]

    cash_item = next((x for x in state["money"]["items"] if x["kind"] == "cash"), None)
    edits: dict[str, Any] = {
        "world": {
            "health": 250,
            "lucia": {"meter": "full"},
            "jason": {"meter": "full", "profile": 4.0},
        },
        "relationshipOverride": {"value": 100, "level": 4},
    }
    neg_jason = state.get("temperament", {}).get("numnegativetemperamentevents", {}).get("jason")
    if neg_jason and neg_jason["value"] > 0:
        edits["stats"] = [
            {
                "group": neg_jason["group"],
                "row": neg_jason["row"],
                "base": neg_jason["base"],
                "qual": neg_jason["qual"],
                "owner": neg_jason["owner"],
                "value": neg_jason["value"],
                "newValue": 0,
                "label": "numnegativetemperamentevents (Jason)",
            }
        ]
    if cash_item and cash_item["value"] < cash_item["max"]:
        edits["money"] = [
            {"inv": cash_item["inv"], "idx": cash_item["idx"], "value": cash_item["value"], "newValue": cash_item["max"]}
        ]
    dry = api.apply_edits({"slotDir": first["slotDir"], "edits": edits, "bumpTime": True}, dry_run=True)
    report["dryRunOk"] = dry["ok"]
    report["logCount"] = len(dry.get("log", []))
    report["verifiedTime"] = dry.get("verifiedTime")
    if out_path:
        Path(out_path).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    if sys.stdout:
        print("headless report:", json.dumps(report, ensure_ascii=False))
    return 0 if dry["ok"] else 2


def _start_app_window(api: EditorAPI, on_loaded: Any | None = None) -> None:
    """Create and run the single-instance WebView2 window."""
    import webview

    window = webview.create_window(
        "GTA VI Save Editor · 热改存档版",
        url=UI_FILE.resolve().as_uri(),
        js_api=api,
        width=1140,
        height=780,
        min_size=(940, 660),
        background_color="#0e0f12",
    )
    api.attach_window(window)
    if on_loaded is not None:
        window.events.loaded += lambda: on_loaded(window)
    start_kwargs = {"debug": False}
    if ICON_FILE.is_file():
        start_kwargs["icon"] = str(ICON_FILE)
    webview.start(**start_kwargs)


def _run_smoke_ui(smoke_out: str) -> int:
    """Launch real WebView2 UI, exercise all Save & Hot-Save controls, write JSON report, and close."""
    api = EditorAPI()
    result_box: dict[str, Any] = {}

    def on_loaded(window: Any) -> None:
        import time

        try:
            window.evaluate_js(
                r"""(async () => {
                  const sleep = ms => new Promise(r => setTimeout(r, ms));
                  try {
                    for (let i = 0; i < 80 && !STATE.current; i++) await sleep(100);
                    const moneyRows = document.querySelectorAll('#moneyList .row').length;
                    const discoveredCount = document.querySelectorAll('#discoveredSelect option').length;
                    const liveTabCount = document.querySelectorAll('#tab-live').length;
                    const zoneSwitchCount = document.querySelectorAll('.zone-switch').length;
                    const hotSaveChk = !!document.getElementById('chkHotSave');
                    const gameSt = await window.pywebview.api.get_game_status(STATE.current.meta.slotDir);

                    document.querySelector('[data-tab="player"]').click();
                    await sleep(60);
                    document.getElementById('btnRelMax').click();
                    const relEdits = collectEdits();

                    document.querySelector('[data-tab="perfect"]').click();
                    await sleep(60);
                    const heistPill = document.getElementById('heistStatusPill').textContent;
                    const endingPill = document.getElementById('endingMetricsPill').textContent;
                    const actRows = document.querySelectorAll('.act-gold-chk').length;
                    document.getElementById('btnGoodEndingFill').click();
                    const endingEdits = collectEdits();

                    document.querySelector('[data-tab="weapons"]').click();
                    await sleep(60);
                    const wpnBaseRows = document.querySelectorAll('.wpn-base-chk').length;
                    const wpnCats = document.querySelectorAll('#wpnCatChips .chip-btn').length;
                    const firstShopChk = document.querySelector('.wpn-shop-chk:not(:disabled)');
                    if (firstShopChk) { firstShopChk.checked = true; firstShopChk.dispatchEvent(new Event('change')); }
                    const wpnEdits = collectEdits();

                    document.querySelector('[data-tab="world"]').click();
                    await sleep(60);
                    const consStdInputs = document.querySelectorAll('#consumablesSection .cons-inp:not([data-exp="1"])').length;
                    document.getElementById('chkConsShowExp')?.click();
                    await sleep(30);
                    const consAllInputs = document.querySelectorAll('#consumablesSection .cons-inp').length;
                    document.getElementById('btnConsFillStd')?.click();
                    const consEdits = collectEdits();

                    document.querySelector('[data-tab="garage"]').click();
                    await sleep(80);
                    const garPropChks = document.querySelectorAll('#garPropGrid .gar-prop-chk').length;
                    document.getElementById('btnGarUnlockAll')?.click();
                    await sleep(40);
                    const garSpotCount = document.querySelectorAll('#garSpotSelect option').length;
                    const milChip = document.querySelector('#garClassChips [data-cls="Military"]');
                    if (milChip) { milChip.click(); await sleep(30); }
                    const garMilRows = document.querySelectorAll('#garListBox .gar-add-btn').length;
                    const firstGarAdd = document.querySelector('#garListBox .gar-add-btn:not(:disabled)');
                    if (firstGarAdd) { firstGarAdd.click(); await sleep(30); }
                    document.querySelector('#garSubTabs [data-gtab="police"]')?.click();
                    await sleep(30);
                    const garPoliceRows = document.querySelectorAll('#garListBox .gar-pol-add-btn').length;
                    const garEdits = collectEdits();
                    document.querySelector('#garSubTabs [data-gtab="all"]')?.click();
                    await sleep(20);

                    document.querySelector('[data-tab="money"]').click();
                    await sleep(40);

                    const noticeNeed = "Based on Save Garage by NotHGM (https://github.com/NotHGM/save-garage)";
                    const noticeZhOk = document.querySelector('footer').textContent.includes(noticeNeed);

                    // Toggle to full English mode and scan all UI chrome containers for stray CJK
                    const langBtn = document.getElementById('btnLangToggle');
                    const hasLangBtn = !!langBtn;
                    const cjkRe = /[\u3400-\u9fff\uf900-\ufaff]/g;
                    let enBtnLabel = "";
                    let enCjkLeaks = [];
                    let noticeEnOk = false;
                    let enPlaceholderOk = false;
                    let backToZhOk = false;
                    if (langBtn) {
                      langBtn.click();
                      await sleep(80);
                      enBtnLabel = langBtn.textContent.trim();
                      noticeEnOk = document.querySelector('footer').textContent.includes(noticeNeed);
                      const wpnPh = document.getElementById('wpnSearchInp')?.placeholder || "";
                      enPlaceholderOk = !cjkRe.test(wpnPh);
                      const checkEls = [
                        ["brand", document.querySelector('header .brand')],
                        ["btnRefresh", document.getElementById('btnRefresh')],
                        ["btnDir", document.getElementById('btnDir')],
                        ["btnApply", document.getElementById('btnApply')],
                        ["nav", document.querySelector('aside.nav .nav-group')],
                        ["saveSrcTitle", document.getElementById('saveSourceBar')?.querySelector('span')],
                        ["saveSrcHelp", document.getElementById('helpSaveDiscover')],
                        ["footer", document.querySelector('footer')],
                        ["tab-money", document.getElementById('tab-money')],
                        ["tab-player", document.getElementById('tab-player')],
                        ["tab-world", document.getElementById('tab-world')],
                        ["tab-weapons", document.getElementById('tab-weapons')],
                        ["tab-garage", document.getElementById('tab-garage')],
                        ["tab-perfect", document.getElementById('tab-perfect')],
                        ["tab-guide", document.getElementById('tab-guide')],
                      ];
                      for (const [name, el] of checkEls) {
                        if (!el) continue;
                        cjkRe.lastIndex = 0;
                        const matches = el.textContent.match(cjkRe);
                        if (matches && matches.length) {
                          const sample = (el.textContent.replace(/\s+/g, ' ').match(/.{0,12}[\u3400-\u9fff]+.{0,12}/) || [""])[0];
                          enCjkLeaks.push(`${name}: ${sample}`);
                        }
                      }
                      // Switch subtabs in weapons tab in EN mode to verify all dynamic lists
                      for (const wt of ["standouts", "variants", "rewards", "base"]) {
                        document.querySelector(`[data-wtab="${wt}"]`)?.click();
                        await sleep(20);
                        cjkRe.lastIndex = 0;
                        const m = document.getElementById('wpnListBox')?.textContent.match(cjkRe);
                        if (m && m.length) {
                          const sample = (document.getElementById('wpnListBox').textContent.replace(/\s+/g, ' ').match(/.{0,12}[\u3400-\u9fff]+.{0,12}/) || [""])[0];
                          enCjkLeaks.push(`wpn-${wt}: ${sample}`);
                        }
                      }
                      for (const gt of ["police", "owned", "all"]) {
                        document.querySelector(`#garSubTabs [data-gtab="${gt}"]`)?.click();
                        await sleep(20);
                        cjkRe.lastIndex = 0;
                        const m = document.getElementById('garListBox')?.textContent.match(cjkRe);
                        if (m && m.length) {
                          const sample = (document.getElementById('garListBox').textContent.replace(/\s+/g, ' ').match(/.{0,12}[\u3400-\u9fff]+.{0,12}/) || [""])[0];
                          enCjkLeaks.push(`gar-${gt}: ${sample}`);
                        }
                      }
                      const garPh = document.getElementById('garSearchInp')?.placeholder || "";
                      const garPlatePh = document.getElementById('garPlateInp')?.placeholder || "";
                      if (cjkRe.test(garPh) || cjkRe.test(garPlatePh)) {
                        enCjkLeaks.push("gar-placeholder");
                      }
                      langBtn.click();
                      await sleep(60);
                      backToZhOk = langBtn.textContent.trim() === "EN";
                    }

                    window.__SMOKE_OUT = {
                      discoveredCount, moneyRows, liveTabCount, zoneSwitchCount,
                      hotSaveChk, hasGameStatus: !!(gameSt && gameSt.ok),
                      heistPill, endingPill, actRows,
                      wpnBaseRows, wpnCats,
                      consStdInputs, consAllInputs,
                      hasConsEdit: !!(consEdits && consEdits.consumables),
                      garPropChks, garSpotCount, garMilRows, garPoliceRows,
                      hasGarGive: !!(garEdits && garEdits.garage && garEdits.garage.properties && garEdits.garage.properties.give && garEdits.garage.properties.give.length),
                      hasGarAdd: !!(garEdits && garEdits.garage && garEdits.garage.add && garEdits.garage.add.length),
                      hasWpnEdit: !!(wpnEdits && wpnEdits.weaponsEdit),
                      hasEndingMoney: !!(endingEdits && endingEdits.money && endingEdits.money.length),
                      hasRelOverride: !!relEdits.relationshipOverride,
                      relEdits: relEdits.relationshipOverride,
                      hasLangBtn, enBtnLabel, noticeZhOk, noticeEnOk, enPlaceholderOk, backToZhOk, enCjkLeaks,
                      errText: document.getElementById('errorBanner').textContent
                    };
                  } catch (e) {
                    window.__SMOKE_OUT = { jsError: String(e) };
                  } finally {
                    window.__SMOKE_DONE = true;
                  }
                })()"""
            )
            for _ in range(120):
                if window.evaluate_js("window.__SMOKE_DONE === true"):
                    break
                time.sleep(0.1)
            result_box["ui"] = window.evaluate_js("window.__SMOKE_OUT") or {}
        except Exception as exc:
            result_box["error"] = repr(exc)
        finally:
            Path(smoke_out).write_text(json.dumps(result_box, indent=2, ensure_ascii=False), encoding="utf-8")
            window.destroy()

    _start_app_window(api, on_loaded=on_loaded)
    ui_res = result_box.get("ui") or {}
    ok = (
        bool(ui_res)
        and not ui_res.get("errText")
        and not ui_res.get("jsError")
        and ui_res.get("hasLangBtn")
        and ui_res.get("enBtnLabel") == "中文"
        and ui_res.get("noticeZhOk")
        and ui_res.get("noticeEnOk")
        and ui_res.get("enPlaceholderOk")
        and ui_res.get("backToZhOk")
        and ui_res.get("consStdInputs", 0) >= 18
        and ui_res.get("consAllInputs", 0) >= 28
        and ui_res.get("garPropChks", 0) >= 15
        and ui_res.get("garMilRows", 0) >= 6
        and ui_res.get("garPoliceRows", 0) >= 20
        and ui_res.get("hasGarGive")
        and ui_res.get("hasGarAdd")
        and not ui_res.get("enCjkLeaks")
    )
    return 0 if ok else 3


def main() -> int:
    parser = argparse.ArgumentParser(description="GTA VI (VODKA) 一体化存档 + 实时热修改器")
    parser.add_argument("--headless-test", action="store_true", help="只读加载存档并执行无损 dry-run 校验测试")
    parser.add_argument("--out", help="将无头或 UI 自检结果输出到指定 JSON 文件（适配 --windowed exe）")
    parser.add_argument("--smoke-ui", help="启动真实窗口执行 UI 双区联动与功能冒烟自检并将结果写入 JSON")
    args = parser.parse_args()

    if args.headless_test:
        return _run_headless_test(args.out)
    if args.smoke_ui:
        return _run_smoke_ui(args.smoke_ui)

    _start_app_window(EditorAPI())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
