"""
chest_runner.py — Zero-Memory-Write 3D Closed-Loop Daily Chest Runner (v4)
- Real Hero/Mount body XYZ + mounted/flying telemetry (hasHero=true)
- Zero-vision BigMap Auto-Teleport (M -> drag if offscreen -> click TP -> click "传送" -> wait load)
- Auto-mount (Slot 1 森彩灵蝶; Slot 2 怯影之翼 E-skill hook preserved for Mimics)
- Direct-LOS-First + Wing-Clearance Repulsion + Full 3D Stuck Escape
- Press F8 anytime for instant emergency stop.
"""
import ctypes
import ctypes.wintypes
# Enable Per-Monitor DPI Awareness BEFORE any Win32/Tkinter calls so 125%/150%/175%/200% scaling never offsets clicks!
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import json
import math
import os
import sys
import time
import traceback

IS_FROZEN = getattr(sys, "frozen", False)
EXE_DIR = os.path.dirname(sys.executable) if IS_FROZEN else os.path.dirname(os.path.abspath(__file__))
BUNDLE_DIR = getattr(sys, "_MEIPASS", EXE_DIR)

_LOCAL_APP_DATA = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
STATE_DIR = os.path.join(_LOCAL_APP_DATA, "AzurChestRunner", "state")
TELEM_PATH = os.path.join(STATE_DIR, "telemetry.json")
TARGET_TXT = os.path.join(STATE_DIR, "target.txt")
ACTIVE_FLAG = os.path.join(STATE_DIR, "active.flag")
LOG_DIR = os.path.join(EXE_DIR, "logs")
LOG_PATH = os.path.join(STATE_DIR, "runner.log")
RUN_LOG_PATH = None

def _resolve_plan_file(filename):
    for p in (
        os.path.join(BUNDLE_DIR, "plans", filename),
        os.path.join(EXE_DIR, "plans", filename),
        os.path.join(EXE_DIR, "state", filename),
        os.path.join(STATE_DIR, filename),
    ):
        if os.path.exists(p):
            return p
    return os.path.join(EXE_DIR, "state", filename)

CONFIG = {
    "cruise_mount_slot": 1,   # 1号位: 森彩灵蝶 (高速巡航)
    "log_retain_days": 7,     # 默认保留7天日志，可通过 --log-retain-days 调整 (0=永久保留)
    "combat_mount_slot": 2,   # 2号位: 怯影之翼 (后续 E 技能打宝箱怪)
    "keys": {
        "forward":  0x11,     # W
        "back":     0x1F,     # S
        "left":     0x1E,     # A
        "right":    0x20,     # D
        "ascend":   0x39,     # Space
        "descend":  0x1D,     # Left Ctrl
        "interact": 0x21,     # F
        "skill_e":  0x12,     # E
        "mount":    0x14,     # T
        "map":      0x32,     # M
        "esc":      0x01,     # Esc
    },
    "stop_vk": 0x77,          # F8 emergency stop
    "arrive_radius_3d": 4.8,  # tighter now that hasHero=True!
    "arrive_radius_2d": 4.0,
}



STOP_KEY_MAP = {
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73,
    "F5": 0x74, "F6": 0x75, "F7": 0x76, "F8": 0x77,
    "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
    "END": 0x23, "HOME": 0x24, "INSERT": 0x2D, "DELETE": 0x2E,
    "PAUSE": 0x13, "SCROLLLOCK": 0x91,
}

def resolve_stop_key(name):
    key = str(name or "F8").strip().upper()
    if key in STOP_KEY_MAP:
        return key, STOP_KEY_MAP[key]
    return "F8", 0x77


class OverlayHUD:
    """Always-on-top, click-through, non-focus-stealing floating status pill over the game window."""
    def __init__(self, game_hwnd, stop_key_name="F8"):
        self.game_hwnd = game_hwnd
        self.stop_key_name = stop_key_name
        self._text = f"自动开箱就绪 | 按 [{stop_key_name}] 紧急停止"
        self._bg = "#141923"
        self._fg = "#F8FAFC"
        self._stop_ev = False
        self._thread = None

    def start(self):
        import threading
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def update(self, text, warn=False):
        self._text = f"{text}  |  急停: [{self.stop_key_name}]"
        self._bg = "#7C2D12" if warn else "#141923"

    def close(self):
        self._stop_ev = True

    def _run(self):
        try:
            import tkinter as tk
            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            try:
                root.attributes("-alpha", 0.86)
            except Exception:
                pass
            root.configure(bg=self._bg)
            lbl = tk.Label(
                root,
                text=self._text,
                fg=self._fg,
                bg=self._bg,
                font=("Microsoft YaHei UI", 10, "bold"),
                padx=14,
                pady=5,
            )
            lbl.pack()
            root.update_idletasks()

            # Make window click-through & non-activating (WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
            try:
                hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
                GWL_EXSTYLE = -20
                style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                style |= 0x00080000 | 0x00000020 | 0x08000000 | 0x00000080
                ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
            except Exception:
                pass

            def tick():
                if self._stop_ev:
                    try:
                        root.destroy()
                    except Exception:
                        pass
                    return
                try:
                    lbl.configure(text=self._text, bg=self._bg)
                    root.configure(bg=self._bg)
                    root.update_idletasks()
                    w = root.winfo_reqwidth()
                    # Position at top-center of game window (or primary screen fallback)
                    rect = ctypes.wintypes.RECT()
                    if self.game_hwnd and ctypes.windll.user32.GetWindowRect(self.game_hwnd, ctypes.byref(rect)):
                        gx = rect.left + max(0, (rect.right - rect.left - w) // 2)
                        gy = rect.top + 38
                    else:
                        sw = root.winfo_screenwidth()
                        gx = max(0, (sw - w) // 2)
                        gy = 18
                    root.geometry(f"+{gx}+{gy}")
                except Exception:
                    pass
                root.after(200, tick)

            root.after(100, tick)
            root.mainloop()
        except Exception:
            pass

REGIONS = {
    "valley": {
        "key": "valley",
        "name": "新芽山谷",
        "world_id": 100,
        "plan": _resolve_plan_file("plan_100_all47.json"),
        "entry_tp": ("狼嚎平原", (-227.32, 137.31, -602.82)),
        "exclude_ids": set(),
        "aliases": ("valley", "100", "山谷", "新芽山谷", "xin_ya"),
    },
    "fls": {
        "key": "fls",
        "name": "弗利斯城邦",
        "world_id": 101,
        "plan": _resolve_plan_file("plan_101_all50.json"),
        "entry_tp": ("缤纷巡游团", (-33.88, 235.67, 630.74)),
        "exclude_ids": {"151001"},  # 排除地下220m洞窟点位
        "aliases": ("fls", "101", "弗利斯", "弗利斯城邦", "fulisi"),
    },
    "village": {
        "key": "village",
        "name": "夏露露村",
        "world_id": 200,
        "plan": _resolve_plan_file("plan_200_all3.json"),
        "entry_tp": ("夏露露村", (-29.11, 22.51, -61.35)),
        "exclude_ids": set(),
        "aliases": ("village", "200", "夏露露", "夏露露村", "xll", "charulu"),
    },
}

def resolve_region(name):
    if not name:
        return None
    low = str(name).strip().lower()
    for r in REGIONS.values():
        if low in (a.lower() for a in r["aliases"]):
            return r
    return None

def _extract_spot_id(label):
    import re as _re
    m = _re.search(r"#(\d+)", str(label or ""))
    return m.group(1) if m else None

def load_plan_steps(plan_path, exclude_ids=None, radar_only=False, live_data=None, include_mimic_in_radar=False):
    exclude_ids = set(exclude_ids or ())
    with open(plan_path, "r", encoding="utf-8") as fp:
        raw_plan = json.load(fp)
    # Filter excluded IDs first
    filtered = []
    for x in raw_plan:
        if x.get("kind") == "FLY" and _extract_spot_id(x.get("label")) in exclude_ids:
            continue
        filtered.append(x)

    if not radar_only:
        return [
            (x["kind"], x["label"], tuple(x["xyz"]), x.get("cruise_y"), tuple(x["icon_xyz"]) if x.get("icon_xyz") else None)
            for x in filtered
        ], {"mode": "all_spots", "kept_fly": sum(1 for x in filtered if x["kind"] == "FLY"), "skipped_mimic": 0}

    # Radar-only dynamic filtering: keep only FLY spots matching live chest_daily (excluding chest_mimic unless requested)
    live_items = (live_data or {}).get("items", [])
    groups = []
    cur = None
    skipped_mimics = 0
    for x in filtered:
        if x["kind"] == "TP":
            cur = {"tp": x, "flies": []}
            groups.append(cur)
        elif x["kind"] == "FLY":
            hit = match_live_chest(tuple(x["xyz"]), {"items": live_items}, max_dist=8.5)
            if not hit:
                continue
            is_m = (hit.get("cat") == "chest_mimic")
            if is_m and not include_mimic_in_radar:
                skipped_mimics += 1
                continue
            if cur is not None:
                cur["flies"].append(x)
            else:
                groups.append({"tp": None, "flies": [x]})

    out = []
    kept_fly = 0
    kept_tp = 0
    for g in groups:
        if not g["flies"]:
            continue
        anchor = tuple(g["tp"]["xyz"]) if g["tp"] is not None else None
        if g["tp"] is not None:
            x = g["tp"]
            out.append((x["kind"], x["label"], tuple(x["xyz"]), x.get("cruise_y"), tuple(x["icon_xyz"]) if x.get("icon_xyz") else None))
            kept_tp += 1
        # Greedy nearest-neighbor ordering within each TP cluster to eliminate back-and-forth long legs
        rem = list(g["flies"])
        ordered = []
        cur_p = anchor
        while rem:
            if cur_p is None:
                nxt = rem.pop(0)
            else:
                best_i = min(range(len(rem)), key=lambda i: math.dist(cur_p, tuple(rem[i]["xyz"])))
                nxt = rem.pop(best_i)
            ordered.append(nxt)
            cur_p = tuple(nxt["xyz"])
        for x in ordered:
            out.append((x["kind"], x["label"], tuple(x["xyz"]), x.get("cruise_y"), tuple(x["icon_xyz"]) if x.get("icon_xyz") else None))
            kept_fly += 1
    return out, {"mode": "radar_only", "kept_tp": kept_tp, "kept_fly": kept_fly, "skipped_mimic": skipped_mimics}

# World Boss aggro no-fly cylinders (x, y, z, horizontal_radius, safe_altitude_above_boss)
# Prevents flying low through a Boss arena and getting force-dismounted by combat!
BOSS_ZONES = {
    100: [
        ("铁鬃霸主", -154.11, 103.61, -326.54, 26.0, 26.0),
        ("森彩灵蝶", -301.52, 157.44,  167.34, 26.0, 26.0),
        ("巨刺凶鸟",  207.20, 275.31,  168.60, 26.0, 26.0),
        ("角斗蜥",     92.29, 133.34, -477.74, 26.0, 26.0),
        ("怯影之翼", -700.00, 101.54,  196.00, 26.0, 26.0),
        ("帝那图姆", -409.62, 104.77,  381.16, 26.0, 26.0),
    ],
    101: [
        ("雷冠牦",         980.69, 176.24, 1595.89, 28.0, 26.0),
        ("炎鬃霸主",       551.70, 232.71,  115.10, 28.0, 26.0),
        ("幻域兽·柯瑞夏",   347.40, 210.28,  435.09, 28.0, 26.0),
        ("幻域兽·阿玛尔蒂亚", 1344.20, 171.59, 1415.50, 28.0, 26.0),
    ],
}

def boss_safe_floor(world_id, px, pz, gx, gz):
    """If current pos or lookahead path enters a Boss arena, return minimum safe Y and whether to climb before advancing."""
    zones = BOSS_ZONES.get(world_id, ())
    d2d_goal = math.hypot(gx - px, gz - pz)
    if d2d_goal < 14.0:
        return None, False  # Already over target chest -> allow vertical descent!
    min_safe_y = None
    must_climb_first = False
    seg_dx, seg_dz = gx - px, gz - pz
    seg_len = math.hypot(seg_dx, seg_dz)
    for _, bx, by, bz, br, bh in zones:
        d_now = math.hypot(px - bx, pz - bz)
        d_goal = math.hypot(gx - bx, gz - bz)
        if d_goal < br * 1.05:
            continue
        d_path = d_now
        if seg_len > 1.0:
            ux, uz = seg_dx / seg_len, seg_dz / seg_len
            t_proj = max(0.0, min(min(seg_len, 50.0), (bx - px) * ux + (bz - pz) * uz))
            d_path = math.hypot((px + ux * t_proj) - bx, (pz + uz * t_proj) - bz)
        if d_now < br + 8.0 or d_path < br:
            sy = by + bh
            if min_safe_y is None or sy > min_safe_y:
                min_safe_y = sy
            if d_now < br + 6.0:
                must_climb_first = True
    return min_safe_y, must_climb_first

PUL = ctypes.POINTER(ctypes.c_ulong)
class KeyBdInput(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", PUL)]
class MouseInput(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", PUL)]
class Input_I(ctypes.Union):
    _fields_ = [("ki", KeyBdInput), ("mi", MouseInput)]
class Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("ii", Input_I)]

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_SCANCODE, KEYEVENTF_KEYUP = 0x0008, 0x0002
MOUSEEVENTF_MOVE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0001, 0x0002, 0x0004
user32 = ctypes.windll.user32

def init_run_logs(retain_days=7):
    """Create a timestamped log file in LOG_DIR and prune logs older than retain_days."""
    global RUN_LOG_PATH
    os.makedirs(STATE_DIR, exist_ok=True)
    os.makedirs(LOG_DIR, exist_ok=True)
    open(LOG_PATH, "w", encoding="utf-8").close()
    ts = time.strftime("%Y%m%d_%H%M%S")
    RUN_LOG_PATH = os.path.join(LOG_DIR, f"chest_runner_{ts}.log")
    run_jsonl = os.path.join(LOG_DIR, f"chest_runner_{ts}.jsonl")
    open(RUN_LOG_PATH, "w", encoding="utf-8").close()
    pruned = 0
    if retain_days is not None and retain_days > 0:
        cutoff = time.time() - retain_days * 86400.0
        for fn in os.listdir(LOG_DIR):
            if fn.startswith("chest_runner_") and (fn.endswith(".log") or fn.endswith(".jsonl")):
                fp = os.path.join(LOG_DIR, fn)
                try:
                    if os.path.isfile(fp) and os.path.getmtime(fp) < cutoff:
                        os.remove(fp)
                        pruned += 1
                except Exception:
                    pass
    return RUN_LOG_PATH, run_jsonl, pruned

def log(msg):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    if RUN_LOG_PATH:
        with open(RUN_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")

def send_key(scan, down=True):
    flags = KEYEVENTF_SCANCODE | (0 if down else KEYEVENTF_KEYUP)
    extra = ctypes.c_ulong(0)
    inp = Input(INPUT_KEYBOARD, Input_I(ki=KeyBdInput(0, scan, flags, 0, ctypes.pointer(extra))))
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))

def tap_key(key_name, hold_s=0.06):
    scan = CONFIG["keys"][key_name]
    send_key(scan, True)
    time.sleep(hold_s)
    send_key(scan, False)

def move_mouse_rel(dx, dy=0):
    extra = ctypes.c_ulong(0)
    inp = Input(INPUT_MOUSE, Input_I(mi=MouseInput(int(dx), int(dy), 0, MOUSEEVENTF_MOVE, 0, ctypes.pointer(extra))))
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))

def mouse_btn(down=True):
    extra = ctypes.c_ulong(0)
    inp = Input(INPUT_MOUSE, Input_I(mi=MouseInput(0, 0, 0, MOUSEEVENTF_LEFTDOWN if down else MOUSEEVENTF_LEFTUP, 0, ctypes.pointer(extra))))
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))

MOUSEEVENTF_WHEEL = 0x0800
def scroll_wheel(delta=-120):
    extra = ctypes.c_ulong(0)
    md = ctypes.c_ulong(delta & 0xFFFFFFFF).value
    inp = Input(INPUT_MOUSE, Input_I(mi=MouseInput(0, 0, md, MOUSEEVENTF_WHEEL, 0, ctypes.pointer(extra))))
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))

LIVE_CHESTS_PATH = os.path.join(STATE_DIR, "live_daily_chests.json")
def read_live_chests():
    try:
        with open(LIVE_CHESTS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"worldId": 0, "items": []}

def match_live_chest(xyz, live_data, max_dist=8.5):
    best = None
    best_d = max_dist
    for it in live_data.get("items", []):
        d = math.dist(xyz, (it["x"], it["y"], it["z"]))
        if d <= best_d:
            best_d = d
            best = it
    return best

CHEST_PROMPT_KEYWORDS = ("宝箱", "开启", "打开", "木箱", "铁箱", "金箱", "圣箱")
def _is_chest_text(txt):
    return any(k in (txt or "") for k in CHEST_PROMPT_KEYWORDS)

def has_chest_prompt(inter):
    if not inter or not inter.get("items"):
        return False
    return any(_is_chest_text(it.get("t", "")) for it in inter["items"])

def is_chest_selected(inter):
    if not inter:
        return False
    if _is_chest_text(inter.get("selected", "")):
        return True
    items = inter.get("items", [])
    if len(items) == 1 and _is_chest_text(items[0].get("t", "")):
        return True
    sel_items = [it for it in items if it.get("s")]
    return len(sel_items) == 1 and _is_chest_text(sel_items[0].get("t", ""))

LIVE_EGGS_PATH = os.path.join(STATE_DIR, "live_eggs.json")
EGG_TIER_CATS = {
    "r4": {"dyn_egg_r4"},
    "rare": {"dyn_egg_rare", "fixed_egg_rare"},
    "elem": {"dyn_egg_elem"},
    "normal": {"dyn_egg_normal", "fixed_egg_normal"},
}

def resolve_egg_cats(tiers_str):
    raw = str(tiers_str or "radar").strip().lower()
    if raw in ("", "radar", "ui", "checked", "雷达"):
        return "radar"
    if raw in ("all", "全部", "*"):
        out = set()
        for s in EGG_TIER_CATS.values():
            out |= s
        return out
    out = set()
    for tok in raw.replace(";", ",").split(","):
        tok = tok.strip()
        if tok in EGG_TIER_CATS:
            out |= EGG_TIER_CATS[tok]
    return out or (EGG_TIER_CATS["r4"] | EGG_TIER_CATS["rare"] | EGG_TIER_CATS["elem"])

def read_live_eggs():
    try:
        with open(LIVE_EGGS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"worldId": 0, "items": []}

def match_live_egg(xyz, live_data, max_dist=8.5, live_id=None):
    items = (live_data or {}).get("items", [])
    if live_id is not None and str(live_id).strip() != "":
        sid = str(live_id)
        for it in items:
            if str(it.get("id")) == sid:
                return it
        # Strict ID mode: never fall back to nearby eggs in the same nest!
        return None
    best, best_d = None, max_dist
    for it in items:
        d = math.dist(xyz, (it["x"], it["y"], it["z"]))
        if d < best_d:
            best, best_d = it, d
    return best

EGG_PROMPT_KEYWORDS = ("蛋", "奇波", "神秘的蛋", "たまご", "卵", "egg")
def _is_egg_text(txt):
    t = str(txt or "").lower()
    return any(k in t for k in EGG_PROMPT_KEYWORDS)

def has_egg_prompt(inter):
    if not inter:
        return False
    return any(_is_egg_text(it.get("t", "")) for it in inter.get("items", [])) or _is_egg_text(inter.get("selected", ""))

def is_egg_selected(inter):
    if not inter:
        return False
    if _is_egg_text(inter.get("selected", "")):
        return True
    items = inter.get("items", [])
    if len(items) == 1 and _is_egg_text(items[0].get("t", "")):
        return True
    sel_items = [it for it in items if it.get("s")]
    return len(sel_items) == 1 and _is_egg_text(sel_items[0].get("t", ""))

def build_egg_plan(live_eggs, region_tps, allowed_cats, cur_pos=None, sample_n=0):
    raw_items = (live_eggs or {}).get("items", [])
    if allowed_cats == "radar":
        # Follow whatever egg checkboxes are currently enabled in the in-game radar UI ("en": true)
        has_en_flag = any("en" in it for it in raw_items)
        if has_en_flag:
            items = [it for it in raw_items if it.get("en") is True]
        else:
            fallback = EGG_TIER_CATS["r4"] | EGG_TIER_CATS["rare"] | EGG_TIER_CATS["elem"]
            items = [it for it in raw_items if it.get("cat") in fallback]
    else:
        items = [it for it in raw_items if it.get("cat") in allowed_cats]
    if not items:
        return [], {"total_live": len(raw_items), "kept_egg": 0, "kept_tp": 0}
    if sample_n > 0:
        if cur_pos is not None:
            items.sort(key=lambda it: math.dist(cur_pos, (it["x"], it["y"], it["z"])))
        items = items[:sample_n]

    clusters = {}
    direct = []
    for it in items:
        exyz = (it["x"], it["y"], it["z"])
        d_cur = math.dist(cur_pos, exyz) if cur_pos is not None else 9999.0
        if region_tps:
            best_tp = min(region_tps, key=lambda tp: math.dist(tp[1], exyz))
            d_tp = math.dist(best_tp[1], exyz)
            if cur_pos is not None and d_cur <= max(180.0, d_tp + 60.0):
                direct.append(it)
            else:
                clusters.setdefault(best_tp[0], {"tp": best_tp, "eggs": []})["eggs"].append(it)
        else:
            direct.append(it)

    out = []
    kept_tp = 0
    kept_egg = 0

    def emit_ordered(egg_list, start_pt):
        nonlocal kept_egg
        rem = list(egg_list)
        cp = start_pt
        while rem:
            if cp is None:
                nxt = rem.pop(0)
            else:
                bi = min(range(len(rem)), key=lambda i: math.dist(cp, (rem[i]["x"], rem[i]["y"], rem[i]["z"])))
                nxt = rem.pop(bi)
            lbl = f"{nxt.get('name') or nxt.get('cat')}#{nxt.get('id')}"
            out.append(("EGG", lbl, (nxt["x"], nxt["y"], nxt["z"]), None, str(nxt.get("id"))))
            cp = (nxt["x"], nxt["y"], nxt["z"])
            kept_egg += 1

    if direct:
        emit_ordered(direct, cur_pos)

    c_list = list(clusters.values())
    if cur_pos is not None:
        c_list.sort(key=lambda c: math.dist(cur_pos, c["tp"][1]))
    for c in c_list:
        tp_lbl, tp_xyz, tp_icon = c["tp"]
        out.append(("TP", tp_lbl, tp_xyz, None, tp_icon))
        kept_tp += 1
        emit_ordered(c["eggs"], tp_xyz)

    return out, {"total_live": len((live_eggs or {}).get("items", [])), "kept_egg": kept_egg, "kept_tp": kept_tp}

_STOP_LATCHED = False
_STOP_WATCHER_STARTED = False
_ACTIVE_CTRL = None
_ACTIVE_HUD = None

def reset_stop_flag():
    global _STOP_LATCHED
    _STOP_LATCHED = False
    # Drain any stale low-bit press from before startup
    try:
        user32.GetAsyncKeyState(CONFIG["stop_vk"])
    except Exception:
        pass

def start_stop_watcher():
    """Global 25ms background hotkey watcher: a single light tap of F8 (or custom stop key) latches stop immediately."""
    global _STOP_WATCHER_STARTED
    if _STOP_WATCHER_STARTED:
        return
    _STOP_WATCHER_STARTED = True
    reset_stop_flag()
    import threading
    def _watch():
        global _STOP_LATCHED
        while True:
            try:
                vk = CONFIG["stop_vk"]
                if not _STOP_LATCHED and (user32.GetAsyncKeyState(vk) & 0x8001) != 0:
                    _STOP_LATCHED = True
                    if _ACTIVE_CTRL is not None:
                        try:
                            _ACTIVE_CTRL.release_all()
                        except Exception:
                            pass
                    if _ACTIVE_HUD is not None:
                        try:
                            _ACTIVE_HUD.update("收到急停指令，正在安全停止...", warn=True)
                        except Exception:
                            pass
            except Exception:
                pass
            time.sleep(0.025)
    t = threading.Thread(target=_watch, daemon=True)
    t.start()

def is_stop_pressed():
    global _STOP_LATCHED
    if _STOP_LATCHED:
        return True
    if (user32.GetAsyncKeyState(CONFIG["stop_vk"]) & 0x8001) != 0:
        _STOP_LATCHED = True
        return True
    return False

def disable_console_quick_edit():
    """Disable Windows Console QuickEdit Mode so accidental clicks never freeze stdout."""
    try:
        k32 = ctypes.windll.kernel32
        h = k32.GetStdHandle(-10)  # STD_INPUT_HANDLE
        mode = ctypes.wintypes.DWORD()
        if k32.GetConsoleMode(h, ctypes.byref(mode)):
            new_mode = (mode.value & ~0x0040) | 0x0080  # clear ENABLE_QUICK_EDIT_MODE, set ENABLE_EXTENDED_FLAGS
            k32.SetConsoleMode(h, new_mode)
    except Exception:
        pass

def minimize_own_console(restore=False):
    try:
        chwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if chwnd:
            user32.ShowWindow(chwnd, 9 if restore else 6)  # SW_RESTORE=9, SW_MINIMIZE=6
    except Exception:
        pass

def _get_hwnd_exe_name(hwnd):
    try:
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == 0 or pid.value == os.getpid():
            return ""
        hproc = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not hproc:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(512)
            sz = ctypes.wintypes.DWORD(512)
            if ctypes.windll.kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(sz)):
                return os.path.basename(buf.value).lower()
        finally:
            ctypes.windll.kernel32.CloseHandle(hproc)
    except Exception:
        pass
    return ""

def focus_game_window():
    own_console = ctypes.windll.kernel32.GetConsoleWindow()
    target_hwnd = []
    hidden_target_hwnd = []
    fallback_hwnd = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, _):
        if hwnd == own_console:
            return True
        is_vis = bool(user32.IsWindowVisible(hwnd))
        exe = _get_hwnd_exe_name(hwnd)
        if exe == "azurpromilia.exe":
            cls = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls, 64)
            if is_vis:
                if cls.value == "UnityWndClass":
                    target_hwnd.insert(0, hwnd)
                else:
                    target_hwnd.append(hwnd)
            elif cls.value == "UnityWndClass":
                hidden_target_hwnd.append(hwnd)
            return True
        if not is_vis:
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            title = buf.value
            if ("AzurPromilia" in title or "蓝色星原" in title) and "ChestRunner" not in title and "自动" not in title:
                if exe not in ("cmd.exe", "powershell.exe", "windowsterminal.exe", "conhost.exe", "chestrunner.exe"):
                    fallback_hwnd.append(hwnd)
        return True
    user32.EnumWindows(WNDENUMPROC(cb), 0)
    hwnd = target_hwnd[0] if target_hwnd else (hidden_target_hwnd[0] if hidden_target_hwnd else (fallback_hwnd[0] if fallback_hwnd else None))
    if hwnd:
        # 1. Minimize our own console window so it never sits over the game
        minimize_own_console(restore=False)
        time.sleep(0.10)
        # 2. Bring game window reliably to the very top (AttachThreadInput + Z-order punch-through)
        k32 = ctypes.windll.kernel32
        fg = user32.GetForegroundWindow()
        fg_tid = user32.GetWindowThreadProcessId(fg, None)
        cur_tid = k32.GetCurrentThreadId()
        if fg_tid and fg_tid != cur_tid:
            user32.AttachThreadInput(cur_tid, fg_tid, True)
        try:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            else:
                user32.ShowWindow(hwnd, 5)  # SW_SHOW (also recovers WS_VISIBLE=False hidden windows)
            # Brief TOPMOST -> NOTOPMOST forces Windows Z-order above all normal windows
            SWP_NOMOVE_NOSIZE = 0x0001 | 0x0002 | 0x0040
            user32.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-1), 0, 0, 0, 0, SWP_NOMOVE_NOSIZE)
            user32.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-2), 0, 0, 0, 0, SWP_NOMOVE_NOSIZE)
            user32.BringWindowToTop(ctypes.c_void_p(hwnd))
            user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
        finally:
            if fg_tid and fg_tid != cur_tid:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
        time.sleep(0.25)
        return hwnd
    return None

def client_to_screen(hwnd, ux, uy, sw, sh):
    """Map Unity screen coords (ux, uy in 0..sw, 0..sh) to desktop screen pixels."""
    rect = ctypes.wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    cw, ch = max(1, rect.right), max(1, rect.bottom)
    cx = int(ux * cw / max(1, sw))
    cy = int(uy * ch / max(1, sh))
    pt = ctypes.wintypes.POINT(cx, cy)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y

def click_unity_pt(hwnd, ux, uy, sw, sh):
    sx, sy = client_to_screen(hwnd, ux, uy, sw, sh)
    user32.SetCursorPos(sx, sy)
    time.sleep(0.06)
    mouse_btn(True)
    time.sleep(0.06)
    mouse_btn(False)

def drag_unity(hwnd, ux1, uy1, ux2, uy2, sw, sh, steps=12):
    x1, y1 = client_to_screen(hwnd, ux1, uy1, sw, sh)
    x2, y2 = client_to_screen(hwnd, ux2, uy2, sw, sh)
    user32.SetCursorPos(x1, y1)
    move_mouse_rel(0, 0)
    time.sleep(0.06)
    mouse_btn(True)
    time.sleep(0.06)
    for i in range(1, steps + 1):
        nx = int(x1 + (x2 - x1) * i / steps)
        ny = int(y1 + (y2 - y1) * i / steps)
        user32.SetCursorPos(nx, ny)
        move_mouse_rel(0, 0)
        time.sleep(0.025)
    mouse_btn(False)
    time.sleep(0.20)

def read_telem():
    for _ in range(3):
        try:
            with open(TELEM_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            time.sleep(0.02)
    return None

def write_target(content: str):
    """Write TARGET_TXT atomically with retry so concurrent Lua reads on Windows never raise PermissionError."""
    tmp_path = TARGET_TXT + ".tmp"
    last_err = None
    for attempt in range(6):
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(content)
            os.replace(tmp_path, TARGET_TXT)
            return True
        except OSError as e:
            last_err = e
            time.sleep(0.04 * (attempt + 1))
    try:
        with open(TARGET_TXT, "w", encoding="utf-8") as f:
            f.write(content)
        return True
    except OSError as e:
        log(f"[WARN] write_target failed after retries: {e} (prev={last_err})")
        return False

def wrap_deg(a):
    return (a + 180.0) % 360.0 - 180.0


def is_in_battle(t):
    return bool(t and (t.get("inBattle") or t.get("checkBattle")))


class ClosedLoopController:
    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.held = set()
        self.px_per_deg = 10.5
        self._fwd_hold_t0 = None
        self._auto_fwd_armed = False

    def cancel_auto_forward(self):
        """Cancel Azur Promilia mount auto-forward (triggered when W is held >= 2s) by tapping S briefly."""
        if "forward" in self.held:
            send_key(CONFIG["keys"]["forward"], False)
            self.held.discard("forward")
        self._fwd_hold_t0 = None
        self._auto_fwd_armed = False
        send_key(CONFIG["keys"]["back"], True)
        time.sleep(0.07)
        send_key(CONFIG["keys"]["back"], False)

    def hold(self, key_name, state: bool):
        scan = CONFIG["keys"][key_name]
        if state and key_name not in self.held:
            send_key(scan, True)
            self.held.add(key_name)
            if key_name == "forward":
                self._fwd_hold_t0 = time.time()
        elif not state and key_name in self.held:
            send_key(scan, False)
            self.held.remove(key_name)
            if key_name == "forward":
                held_dur = (time.time() - self._fwd_hold_t0) if self._fwd_hold_t0 else 0.0
                self._fwd_hold_t0 = None
                if held_dur >= 1.35:
                    # Mount auto-forward likely engaged -> tap S briefly to cancel forward drift
                    self._auto_fwd_armed = False
                    send_key(CONFIG["keys"]["back"], True)
                    time.sleep(0.07)
                    send_key(CONFIG["keys"]["back"], False)

    def release_all(self):
        had_long_fwd = ("forward" in self.held and self._fwd_hold_t0 is not None and (time.time() - self._fwd_hold_t0) >= 1.35)
        for k in list(self.held):
            send_key(CONFIG["keys"][k], False)
        self.held.clear()
        self._fwd_hold_t0 = None
        if had_long_fwd:
            send_key(CONFIG["keys"]["back"], True)
            time.sleep(0.07)
            send_key(CONFIG["keys"]["back"], False)

    def calibrate_mouse(self):
        t0 = read_telem()
        if not t0:
            return
        y0 = t0["yaw"]
        for _ in range(4):
            move_mouse_rel(25, 0)
            time.sleep(0.03)
        time.sleep(0.15)
        t1 = read_telem()
        if t1:
            dyaw = wrap_deg(t1["yaw"] - y0)
            if abs(dyaw) > 1.5:
                self.px_per_deg = 100.0 / dyaw
                log(f"[CALIB] +100px -> dYaw={dyaw:+.1f} deg => px_per_deg={self.px_per_deg:.2f}")
            else:
                log(f"[CALIB] Low yaw response (dYaw={dyaw:+.1f}), keeping px_per_deg={self.px_per_deg:.2f}")

    def escape_burst(self, duration_s=3.0, turn_deg=0.0):
        """Fly away + climb along clearest ray to break water/slope/unreported-aggro locks."""
        self.release_all()
        t = read_telem()
        if t and not t.get("mounted") and t.get("canMount", True):
            tap_key("mount", 0.08)
            time.sleep(0.35)
            t = read_telem()
        if abs(turn_deg) > 1.0:
            self.turn_by_deg(turn_deg, steps=5)
        t0 = time.time()
        last_turn = 0.0
        try:
            while time.time() - t0 < duration_s:
                if is_stop_pressed():
                    return
                t = read_telem()
                rays = t.get("rays", {"F": 35.0, "FL": 35.0, "FR": 35.0, "UP": 35.0, "DN": 35.0}) if t else {"F": 35.0, "FL": 35.0, "FR": 35.0, "UP": 35.0, "DN": 35.0}
                if rays["F"] <= 14.0 and (time.time() - last_turn > 0.35):
                    self.turn_by_deg(55.0 if rays["FR"] >= rays["FL"] else -55.0, steps=4)
                    last_turn = time.time()
                self.hold("forward", True)
                self.hold("ascend", rays["UP"] >= 14.0)
                self.hold("descend", False)
                time.sleep(0.1)
        finally:
            self.release_all()
        time.sleep(0.25)

    def disengage_combat(self, max_sec=25.0):
        """Actively break combat leash using live L_BattleDataManager inBattle/checkBattle/canMount state.
        Moves 3D (horizontally along clearest ray + upward climb when mounted) to shake both ground & flying mobs."""
        t = read_telem()
        if not is_in_battle(t):
            return True
        t0 = time.time()
        start_pos = (t["x"], t["y"], t["z"])
        log(f"[COMBAT] inBattle={t.get('inBattle')} checkBattle={t.get('checkBattle')} (mounted={t.get('mounted')}, canMount={t.get('canMount')}) -> breaking leash...")
        self.release_all()
        last_remount_try = 0.0
        last_turn_t = 0.0
        try:
            while time.time() - t0 < max_sec:
                if is_stop_pressed():
                    return False
                t = read_telem()
                if not t:
                    time.sleep(0.08)
                    continue
                if not is_in_battle(t):
                    dist = math.dist((t["x"], t["y"], t["z"]), start_pos)
                    log(f"[COMBAT] Disengaged in {time.time() - t0:.2f}s (moved {dist:.1f}m)!")
                    return True
                # If dismounted and canMount is True, remount immediately to fly away faster
                if not t.get("mounted") and t.get("canMount") and (time.time() - last_remount_try > 1.5):
                    self.release_all()
                    tap_key("mount", 0.08)
                    last_remount_try = time.time()
                    time.sleep(0.35)
                    continue

                rays = t.get("rays", {"F": 35.0, "FL": 35.0, "FR": 35.0, "UP": 35.0, "DN": 35.0})
                # Steer toward clearest horizontal escape direction
                if rays["F"] <= 14.0 and (time.time() - last_turn_t > 0.35):
                    turn = 55.0 if rays["FR"] >= rays["FL"] else -55.0
                    self.turn_by_deg(turn, steps=4)
                    last_turn_t = time.time()
                elif rays["FL"] <= 7.0 and rays["FR"] > rays["FL"]:
                    move_mouse_rel(28, 0)
                elif rays["FR"] <= 7.0 and rays["FL"] > rays["FR"]:
                    move_mouse_rel(-28, 0)

                self.hold("forward", True)
                if t.get("mounted"):
                    # Climb while flying horizontally so both ground and flying mobs lose leash quickly
                    self.hold("ascend", rays["UP"] >= 14.0)
                    self.hold("descend", False)
                else:
                    # On foot: occasionally jump over small terrain bumps
                    self.hold("ascend", rays["F"] <= 7.0)
                time.sleep(0.12)
        finally:
            self.release_all()
        t_end = read_telem()
        ok = not is_in_battle(t_end)
        log(f"[COMBAT] Disengage loop ended (ok={ok}, elapsed={time.time() - t0:.1f}s)")
        return ok

    def switch_to_region(self, r_cfg, timeout_sec=30.0):
        """Zero-memory-write automatic cross-map switch via BigMap -> '世界地图' -> Domain -> Teleporter -> '传送'."""
        target_wid = r_cfg["world_id"]
        target_name = r_cfg["name"]
        tp_name, tp_xyz = r_cfg["entry_tp"]
        tx, ty, tz = tp_xyz

        t_now = read_telem()
        if t_now and t_now.get("worldId") == target_wid and t_now.get("hasHero"):
            return True

        log(f"[MAP SWITCH] 自动切换大地图 -> {target_name} (W{target_wid}, 入口传送点: {tp_name}) ...")
        write_target(f"{tx:.2f},{ty:.2f},{tz:.2f},{tx:.2f},{tz:.2f},{tp_name},{target_wid}")
        time.sleep(0.15)

        self.release_all()
        for k in ("forward", "back", "left", "right", "ascend", "descend"):
            send_key(CONFIG["keys"][k], False)
        time.sleep(0.25)

        t = read_telem()
        if is_in_battle(t):
            self.disengage_combat(max_sec=25.0)
            t = read_telem()

        # 1. Open BigMap
        if not (t and t.get("bigmap", {}).get("open")):
            for map_try in range(4):
                if is_stop_pressed(): return False
                tap_key("map", 0.12)
                for _ in range(14):
                    if is_stop_pressed(): return False
                    time.sleep(0.1)
                    t = read_telem()
                    if t and t.get("bigmap", {}).get("open"):
                        break
                if t and t.get("bigmap", {}).get("open"):
                    break
                if map_try == 0:
                    tap_key("esc", 0.10)
                    time.sleep(0.35)
                    focus_game_window()
                else:
                    self.escape_burst(2.5, turn_deg=45.0 * map_try)
        if not (t and t.get("bigmap", {}).get("open")):
            log(f"[MAP SWITCH] ERR: 大地图未打开，无法自动切图至 {target_name}")
            return False
        time.sleep(0.55)  # wait for BigMap slide-in animation so btn_upper settles

        # 2. If BigMap is not already displaying target_name, click '世界地图' (btn_upper) -> click domain item
        t = read_telem()
        bm = t.get("bigmap", {}) if t else {}
        if target_name not in bm.get("title", ""):
            if not bm.get("wm_open"):
                wbx, wby = bm.get("wb_x", -1), bm.get("wb_y", -1)
                if wbx <= 0 or wby <= 0:
                    log(f"[MAP SWITCH] ERR: 未找到'世界地图'按钮坐标 (wb={wbx},{wby})")
                    tap_key("esc")
                    return False
                log(f"[MAP SWITCH] Clicking '世界地图' button at ({wbx:.0f}, {wby:.0f})")
                click_unity_pt(self.hwnd, wbx, wby, bm["sw"], bm["sh"])
                for _ in range(25):
                    if is_stop_pressed(): return False
                    time.sleep(0.12)
                    t = read_telem()
                    bm = t.get("bigmap", {}) if t else {}
                    if bm.get("wm_open") and bm.get("domains"):
                        break
            if not (bm.get("wm_open") and bm.get("domains")):
                log(f"[MAP SWITCH] ERR: 世界地图界面未弹出或未读到区域列表 (wm_open={bm.get('wm_open')}, domains={bm.get('domains')})")
                tap_key("esc")
                return False
            time.sleep(0.25)
            t = read_telem()
            bm = t.get("bigmap", {}) if t else {}
            dom = next((d for d in bm.get("domains", []) if target_name in d.get("n", "")), None)
            if not dom:
                log(f"[MAP SWITCH] ERR: 世界地图中未找到目标区域 '{target_name}' (domains={bm.get('domains')})")
                tap_key("esc")
                return False
            log(f"[MAP SWITCH] Clicking domain '{dom['n']}' at ({dom['x']:.0f}, {dom['y']:.0f})")
            click_unity_pt(self.hwnd, dom["x"], dom["y"], bm["sw"], bm["sh"])
            switched_view = False
            for _ in range(30):
                if is_stop_pressed(): return False
                time.sleep(0.12)
                t = read_telem()
                bm = t.get("bigmap", {}) if t else {}
                if (not bm.get("wm_open")) and (target_name in bm.get("title", "")):
                    switched_view = True
                    break
            if not switched_view:
                log(f"[MAP SWITCH] ERR: 点击区域后大地图标题未切至 '{target_name}' (cur='{bm.get('title','')}')")
                tap_key("esc")
                return False
            time.sleep(0.45)

        # 3. Drag target teleporter icon into safe central box & click it
        prev_icon = None
        for drag_try in range(24):
            if is_stop_pressed(): return False
            t = read_telem()
            bm = t.get("bigmap", {}) if t else {}
            sw, sh = bm.get("sw", 1920), bm.get("sh", 1080)
            px, py = bm.get("tp_x", -1), bm.get("tp_y", -1)
            if 260 <= px <= sw - 420 and 200 <= py <= sh - 180:
                log(f"[MAP SWITCH] Entry TP icon on screen at ({px:.0f}, {py:.0f}) / {sw}x{sh}")
                break
            dx = (sw * 0.45) - px
            dy = (sh * 0.50) - py
            dist = max(1.0, math.hypot(dx, dy))
            ux, uy = dx / dist, dy / dist
            mid_x, mid_y = sw * 0.46, sh * 0.50
            if prev_icon is not None and math.hypot(px - prev_icon[0], py - prev_icon[1]) < 8.0:
                mid_x += ((drag_try % 3) - 1) * 110.0
                mid_y += (((drag_try // 3) % 3) - 1) * 80.0
            step = min(dist, 360.0)
            x1 = max(320.0, min(sw - 440.0, mid_x - ux * step * 0.5))
            y1 = max(190.0, min(sh - 190.0, mid_y - uy * step * 0.5))
            x2 = max(320.0, min(sw - 440.0, mid_x + ux * step * 0.5))
            y2 = max(190.0, min(sh - 190.0, mid_y + uy * step * 0.5))
            prev_icon = (px, py)
            drag_unity(self.hwnd, x1, y1, x2, y2, sw, sh)
            time.sleep(0.18)

        btn_found = False
        for ox, oy in ((0, 0), (0, -8), (8, 0), (-8, 0), (0, 8)):
            if is_stop_pressed(): return False
            t = read_telem()
            bm = t["bigmap"]
            click_unity_pt(self.hwnd, bm["tp_x"] + ox, bm["tp_y"] + oy, bm["sw"], bm["sh"])
            pop_clicked = False
            for _ in range(10):
                if is_stop_pressed(): return False
                time.sleep(0.11)
                t = read_telem()
                bm = t.get("bigmap", {}) if t else {}
                if bm.get("btn_x", -1) > 0:
                    time.sleep(0.28)
                    t_btn = read_telem()
                    bm_btn = t_btn.get("bigmap", {}) if t_btn else bm
                    bx = bm_btn["btn_x"] if bm_btn.get("btn_x", -1) > 0 else bm["btn_x"]
                    by = bm_btn["btn_y"] if bm_btn.get("btn_y", -1) > 0 else bm["btn_y"]
                    log(f"[MAP SWITCH] Clicking '传送' button at ({bx:.0f}, {by:.0f})")
                    click_unity_pt(self.hwnd, bx, by, bm["sw"], bm["sh"])
                    btn_found = True
                    break
                if (not pop_clicked) and bm.get("pop_x", -1) > 0:
                    time.sleep(0.18)
                    t_pop = read_telem()
                    bm_pop = t_pop.get("bigmap", {}) if t_pop else bm
                    px_pop = bm_pop["pop_x"] if bm_pop.get("pop_x", -1) > 0 else bm["pop_x"]
                    py_pop = bm_pop["pop_y"] if bm_pop.get("pop_y", -1) > 0 else bm["pop_y"]
                    click_unity_pt(self.hwnd, px_pop, py_pop, bm["sw"], bm["sh"])
                    pop_clicked = True
                    time.sleep(0.30)
            if btn_found:
                break

        if not btn_found:
            log(f"[MAP SWITCH] ERR: 未找到 {target_name} 入口传送点的'传送'按钮")
            tap_key("esc")
            return False

        # 4. Wait for worldId to transition to target_wid & hero ready
        t_wait = time.time()
        reclicked = False
        while time.time() - t_wait < timeout_sec:
            if is_stop_pressed(): return False
            time.sleep(0.25)
            t = read_telem()
            if not t:
                continue
            bm_w = t.get("bigmap", {})
            if (not reclicked) and (time.time() - t_wait >= 2.2) and bm_w.get("open") and bm_w.get("btn_x", -1) > 0:
                click_unity_pt(self.hwnd, bm_w["btn_x"], bm_w["btn_y"], bm_w["sw"], bm_w["sh"])
                reclicked = True
            if t.get("worldId") == target_wid and t.get("hasHero") and (not bm_w.get("open")) and (abs(t.get("x", 0.0)) > 0.5 or abs(t.get("z", 0.0)) > 0.5):
                log(f"[MAP SWITCH] 已自动切图进入【{target_name}】(W{target_wid})! pos=({t['x']:.1f},{t['y']:.1f},{t['z']:.1f})")
                time.sleep(2.2)  # wait scene + radar worldItems refresh
                return True
        log(f"[MAP SWITCH] ERR: 等待跨图加载超时 ({timeout_sec:.0f}s)")
        return False

    def teleport_to(self, tp_name, tp_xyz, timeout_sec=20.0, icon_xyz=None):
        """Zero-vision BigMap auto-teleport via read-only screen projection + mouse click."""
        tx, ty, tz = tp_xyz
        ix, iy, iz = icon_xyz if icon_xyz is not None else tp_xyz
        t_now = read_telem()
        start_pos = (t_now["x"], t_now["y"], t_now["z"]) if t_now else (0.0, 0.0, 0.0)
        if t_now and math.dist(start_pos, tp_xyz) <= 80.0 and not t_now.get("bigmap", {}).get("open"):
            log(f"[TP] Already in {tp_name} spawn zone ({math.dist(start_pos, tp_xyz):.1f}m), skipping TP")
            return True

        log(f"[TP] Auto-teleporting to {tp_name} ({tx:.1f}, {ty:.1f}, {tz:.1f})" + (f" [icon=({ix:.1f},{iz:.1f})]" if icon_xyz else "") + " ...")
        write_target(f"{tx:.2f},{ty:.2f},{tz:.2f},{ix:.2f},{iz:.2f},{tp_name}")
        time.sleep(0.15)

        # 1. Release any held keys. Do NOT force-land (airborne M & TP work natively and avoid ground mob aggro!).
        self.release_all()
        for k in ("forward", "back", "left", "right", "ascend", "descend"):
            send_key(CONFIG["keys"][k], False)
        time.sleep(0.25)

        t = read_telem()
        if is_in_battle(t):
            self.disengage_combat(max_sec=25.0)
            t = read_telem()

        if not (t and t.get("bigmap", {}).get("open")):
            for map_try in range(4):
                if is_stop_pressed(): return False
                t = read_telem()
                if is_in_battle(t):
                    self.disengage_combat(max_sec=25.0)
                tap_key("map", 0.12)
                for _ in range(14):
                    if is_stop_pressed(): return False
                    time.sleep(0.1)
                    t = read_telem()
                    if t and t.get("bigmap", {}).get("open"):
                        break
                if t and t.get("bigmap", {}).get("open"):
                    break
                if map_try == 0:
                    menu_open = bool(t and (t.get("inGameplay") is False or t.get("cursorVis") is True))
                    log(f"[TP] M blocked (inBattle={t.get('inBattle') if t else None}, inGame={t.get('inGameplay') if t else None}, cursor={t.get('cursorVis') if t else None}) -> {'Esc + refocus' if menu_open else 'wait aftercast + refocus'}")
                    if menu_open:
                        tap_key("esc", 0.10)
                        time.sleep(0.45)
                    else:
                        time.sleep(1.4)
                    focus_game_window()
                elif map_try == 1:
                    log("[TP] M still blocked -> airborne escape burst (3.0s) to break aggro/terrain lock")
                    self.escape_burst(3.0, turn_deg=0.0)
                elif map_try == 2:
                    log("[TP] M still blocked -> second escape burst (4.0s, +90deg)")
                    self.escape_burst(4.0, turn_deg=90.0)
        if not (t and t.get("bigmap", {}).get("open")):
            log(f"[TP] ERR: BigMap did not open! (inBattle={t.get('inBattle') if t else None}, checkBattle={t.get('checkBattle') if t else None}, mounted={t.get('mounted') if t else None})")
            return False

        time.sleep(0.35)  # wait for BigMap open zoom animation to settle before reading icon coords

        # 2. Bring teleporter icon into safe central clickable box (avoid left/right/top/bottom BigMap UI!)
        prev_icon = None
        for drag_try in range(24):
            if is_stop_pressed(): return False
            if user32.IsIconic(self.hwnd):
                log("[TP] ERR: Game window minimized during TP!")
                return False
            t = read_telem()
            bm = t.get("bigmap", {})
            sw, sh = bm["sw"], bm["sh"]
            px, py = bm["tp_x"], bm["tp_y"]
            if 260 <= px <= sw - 420 and 200 <= py <= sh - 180:
                log(f"[TP] Icon on screen at ({px:.0f}, {py:.0f}) / {sw}x{sh}")
                break
            dx = (sw * 0.45) - px
            dy = (sh * 0.50) - py
            dist = max(1.0, math.hypot(dx, dy))
            ux, uy = dx / dist, dy / dist
            mid_x, mid_y = sw * 0.46, sh * 0.50
            if prev_icon is not None and math.hypot(px - prev_icon[0], py - prev_icon[1]) < 8.0:
                mid_x += ((drag_try % 3) - 1) * 110.0
                mid_y += (((drag_try // 3) % 3) - 1) * 80.0
            step = min(dist, 360.0)
            x1 = max(320.0, min(sw - 440.0, mid_x - ux * step * 0.5))
            y1 = max(190.0, min(sh - 190.0, mid_y - uy * step * 0.5))
            x2 = max(320.0, min(sw - 440.0, mid_x + ux * step * 0.5))
            y2 = max(190.0, min(sh - 190.0, mid_y + uy * step * 0.5))
            log(f"[TP] Drag #{drag_try+1}: icon at ({px:.0f},{py:.0f}) -> ({x1:.0f},{y1:.0f})->({x2:.0f},{y2:.0f})")
            prev_icon = (px, py)
            drag_unity(self.hwnd, x1, y1, x2, y2, sw, sh)
            time.sleep(0.18)

        # 3. Click teleporter icon (with small offset retries + multi-icon overlap popup handling) & wait for "传送" button
        btn_found = False
        for ox, oy in ((0, 0), (0, -8), (8, 0), (-8, 0), (0, 8)):
            if is_stop_pressed(): return False
            t = read_telem()
            bm = t["bigmap"]
            click_unity_pt(self.hwnd, bm["tp_x"] + ox, bm["tp_y"] + oy, bm["sw"], bm["sh"])
            pop_clicked = False
            for _ in range(10):
                if is_stop_pressed(): return False
                time.sleep(0.11)
                t = read_telem()
                bm = t.get("bigmap", {})
                if bm.get("btn_x", -1) > 0:
                    time.sleep(0.28)  # let right-side detail panel slide-in animation settle
                    t_btn = read_telem()
                    bm_btn = t_btn.get("bigmap", {}) if t_btn else bm
                    bx = bm_btn["btn_x"] if bm_btn.get("btn_x", -1) > 0 else bm["btn_x"]
                    by = bm_btn["btn_y"] if bm_btn.get("btn_y", -1) > 0 else bm["btn_y"]
                    log(f"[TP] Clicking '传送' button at ({bx:.0f}, {by:.0f})")
                    click_unity_pt(self.hwnd, bx, by, bm["sw"], bm["sh"])
                    btn_found = True
                    break
                if (not pop_clicked) and bm.get("pop_x", -1) > 0:
                    time.sleep(0.18)  # let overlap popup list finish laying out
                    t_pop = read_telem()
                    bm_pop = t_pop.get("bigmap", {}) if t_pop else bm
                    px_pop = bm_pop["pop_x"] if bm_pop.get("pop_x", -1) > 0 else bm["pop_x"]
                    py_pop = bm_pop["pop_y"] if bm_pop.get("pop_y", -1) > 0 else bm["pop_y"]
                    log(f"[TP] Overlap popup detected -> selecting TP row at ({px_pop:.0f}, {py_pop:.0f})")
                    click_unity_pt(self.hwnd, px_pop, py_pop, bm["sw"], bm["sh"])
                    pop_clicked = True
                    time.sleep(0.30)
            if btn_found:
                break

        if not btn_found:
            log("[TP] ERR: '传送' button not found after clicking icon! Closing map.")
            tap_key("esc")
            return False

        # 4. Wait for loading & player position jump near tp_xyz
        # Note: Boss teleporters (e.g. 森彩灵蝶, 角斗蜥) spawn player ~50-95m outside boss arena!
        t_wait = time.time()
        reclicked = False
        while time.time() - t_wait < timeout_sec:
            if is_stop_pressed(): return False
            time.sleep(0.25)
            t = read_telem()
            if not t:
                continue
            bm_w = t.get("bigmap", {})
            if (not reclicked) and (time.time() - t_wait >= 2.2) and bm_w.get("open") and bm_w.get("btn_x", -1) > 0:
                log(f"[TP] BigMap still open after 2.2s -> re-clicking '传送' at ({bm_w['btn_x']:.0f}, {bm_w['btn_y']:.0f})")
                click_unity_pt(self.hwnd, bm_w["btn_x"], bm_w["btn_y"], bm_w["sw"], bm_w["sh"])
                reclicked = True
            if not bm_w.get("open") and t.get("hasHero"):
                cur_pos = (t["x"], t["y"], t["z"])
                d_tp = math.dist(cur_pos, tp_xyz)
                d_moved = math.dist(cur_pos, start_pos)
                if (d_tp <= 120.0 and d_moved >= 12.0) or d_tp <= 25.0:
                    time.sleep(2.2)  # let loading fade-in & input lock clear completely
                    log(f"[TP] Arrived at {tp_name}! pos=({t['x']:.1f},{t['y']:.1f},{t['z']:.1f}) d_tp={d_tp:.1f}m moved={d_moved:.1f}m")
                    return True
        log(f"[TP] TIMEOUT waiting for arrival at {tp_name}")
        t_end = read_telem()
        if t_end and t_end.get("bigmap", {}).get("open"):
            tap_key("esc", 0.10)
            time.sleep(0.3)
        return False

    def select_mount_slot(self, target_slot=None):
        """Hold T to open mount roulette and click target_slot (1..8) using read-only Unity UI coords."""
        if target_slot is None:
            target_slot = int(CONFIG.get("cruise_mount_slot", 1))
        t = read_telem()
        if not t:
            return False
        m_info = t.get("mount") or {}
        if m_info.get("slot") == target_slot and not m_info.get("wheelOpen"):
            return True

        for attempt in range(1, 3):
            if is_stop_pressed():
                return False
            self.release_all()
            t = read_telem() or {}
            m_info = t.get("mount") or {}
            log(f"[MOUNT] Selecting roulette slot #{target_slot} (cur_slot={m_info.get('slot')}, wheelOpen={m_info.get('wheelOpen')}, try #{attempt})")
            held_t = False
            try:
                if not m_info.get("wheelOpen"):
                    send_key(CONFIG["keys"]["mount"], True)
                    held_t = True
                    for _ in range(18):
                        time.sleep(0.08)
                        t = read_telem() or {}
                        m_info = t.get("mount") or {}
                        if m_info.get("wheelOpen") and len(m_info.get("slots") or []) >= target_slot:
                            break
                slots = m_info.get("slots") or []
                if m_info.get("wheelOpen") and len(slots) >= target_slot:
                    ux, uy = slots[target_slot - 1]
                    if ux > 0 and uy > 0:
                        bm = t.get("bigmap") or {}
                        sw, sh = bm.get("sw", 1600), bm.get("sh", 900)
                        sx, sy = client_to_screen(self.hwnd, ux, uy, sw, sh)
                        user32.SetCursorPos(sx, sy)
                        time.sleep(0.12)
                        mouse_btn(True)
                        time.sleep(0.06)
                        mouse_btn(False)
                        time.sleep(0.10)
            finally:
                if held_t:
                    send_key(CONFIG["keys"]["mount"], False)

            for _ in range(16):
                time.sleep(0.10)
                t = read_telem() or {}
                m_info = t.get("mount") or {}
                if m_info.get("slot") == target_slot and not m_info.get("wheelOpen"):
                    log(f"[MOUNT] Slot #{target_slot} selected OK! (mounted={t.get('mounted')})")
                    time.sleep(0.25)
                    return True
            if (read_telem() or {}).get("mount", {}).get("wheelOpen"):
                tap_key("esc", 0.06)
                time.sleep(0.25)
        log(f"[MOUNT] WARN: Failed to switch to slot #{target_slot} after retries")
        return False

    def ensure_flying(self):
        """Ensure target mount slot (default Slot 1) is selected, mounted, and airborne."""
        t = read_telem()
        if not t:
            return
        target_slot = int(CONFIG.get("cruise_mount_slot", 1))
        m_info = t.get("mount") or {}
        if m_info.get("slot") and (m_info.get("slot") != target_slot or m_info.get("wheelOpen")):
            self.select_mount_slot(target_slot)
            t = read_telem()
            if not t:
                return
        if not t.get("mounted"):
            if is_in_battle(t) and not t.get("canMount", True):
                self.disengage_combat(max_sec=22.0)
                t = read_telem()
            for attempt in range(1, 6):
                if is_stop_pressed(): return
                if is_in_battle(t) and not t.get("canMount", True):
                    self.disengage_combat(max_sec=22.0)
                log(f"[MOUNT] Not mounted -> pressing T to summon mount (try #{attempt})")
                tap_key("mount", 0.08)
                mounted_ok = False
                for _ in range(12):
                    time.sleep(0.1)
                    t = read_telem()
                    if t and t.get("mounted"):
                        log("[MOUNT] Mounted OK!")
                        mounted_ok = True
                        break
                if mounted_ok:
                    time.sleep(0.25)  # wait past brief (0,0,0) mount-swap frame
                    break
        t = read_telem()
        if t and t.get("rays", {}).get("DN", 35.0) <= 3.0:
            y0 = t["y"]
            up0 = t.get("rays", {}).get("UP", 35.0)
            log("[MOUNT] On ground -> taking off (Space)...")
            self.hold("ascend", True)
            time.sleep(0.85)
            self.hold("ascend", False)
            time.sleep(0.15)
            t2 = read_telem()
            if t2 and t2.get("mounted") and up0 >= 14.0 and (t2["y"] - y0) < 1.2:
                log("[MOUNT] Flight soft-lock detected (Space gained <1.2m) -> dismount & remount recovery...")
                tap_key("mount", 0.10)
                time.sleep(1.7)
                for _rm in range(3):
                    t3 = read_telem()
                    if t3 and t3.get("mounted"):
                        break
                    if _rm > 0:
                        tap_key("forward", 0.25)
                        time.sleep(0.15)
                    tap_key("mount", 0.10)
                    for _ in range(14):
                        time.sleep(0.1)
                        t3 = read_telem()
                        if t3 and t3.get("mounted"):
                            break
                self.hold("ascend", True)
                time.sleep(0.95)
                self.hold("ascend", False)
                time.sleep(0.15)

    def turn_by_deg(self, deg, steps=6):
        step_px = (deg * self.px_per_deg) / steps
        for _ in range(steps):
            if is_stop_pressed(): return
            move_mouse_rel(step_px, 0)
            time.sleep(0.03)

    def stuck_escape(self, rays, attempt):
        self.release_all()
        t_cur = read_telem()
        if t_cur and not t_cur.get("mounted"):
            log("  [STUCK ESCAPE] Dismounted -> retrying T to remount")
            tap_key("mount", 0.08)
            time.sleep(0.4)
        elif t_cur and t_cur.get("mounted") and attempt >= 2 and rays["DN"] <= 3.5 and rays["UP"] >= 14.0:
            log(f"  [STUCK ESCAPE #{attempt}] Grounded mount soft-lock -> dismount & remount")
            tap_key("mount", 0.10)
            time.sleep(1.7)
            t_rm = read_telem()
            if t_rm and not t_rm.get("mounted"):
                tap_key("mount", 0.10)
                time.sleep(1.0)
        under_roof = (rays["UP"] <= 14.0)
        pocket_blocked = (rays["F"] <= 7.0 and rays["FL"] <= 7.0 and rays["FR"] <= 7.0)
        vert_key = None
        if under_roof and rays["DN"] >= 7.0:
            vert_key = "descend"
        elif not under_roof and rays["UP"] >= 35.0 and not pocket_blocked:
            vert_key = "ascend"
        elif rays["DN"] >= 7.0:
            vert_key = "descend"

        turn_dir = 1.0 if rays["FR"] > rays["FL"] else (-1.0 if rays["FL"] > rays["FR"] else (1.0 if attempt % 2 == 0 else -1.0))
        turn_deg = turn_dir * (115.0 if (under_roof or pocket_blocked) else 65.0)
        back_s = 1.35 if (under_roof or pocket_blocked) else 0.9
        fwd_s = 1.5 if (under_roof or pocket_blocked) else 0.85
        log(f"  [STUCK ESCAPE #{attempt}] S({back_s:.1f}s) + {vert_key or 'flat'} + turn({turn_deg:+.0f} deg) + W({fwd_s:.1f}s) | rays={rays}")

        self.hold("back", True)
        if vert_key: self.hold(vert_key, True)
        t_end = time.time() + back_s
        while time.time() < t_end:
            if is_stop_pressed(): self.release_all(); return
            time.sleep(0.05)
        self.hold("back", False)
        if vert_key: self.hold(vert_key, False)

        self.turn_by_deg(turn_deg, steps=8)
        self.hold("forward", True)
        t_end = time.time() + fwd_s
        while time.time() < t_end:
            if is_stop_pressed(): self.release_all(); return
            time.sleep(0.05)
        self.release_all()

    def walk_to(self, label, goal_xyz, timeout_sec=40.0):
        """Ground walking + jump/raycast obstacle-avoidance navigation for no-mount maps (e.g. 夏露露村)."""
        gx, gy, gz = goal_xyz
        t_start = time.time()
        last_prog_t = t_start
        t_init = read_telem()
        if not t_init:
            return {"ok": False, "reason": "no_telemetry"}
        last_prog_pos = (t_init["x"], t_init["y"], t_init["z"])
        start_d3 = math.dist(last_prog_pos, goal_xyz)
        min_d3 = start_d3
        dodges, escapes = 0, 0
        last_jump_t = 0.0
        log(f"  [WALK] Ground-only zone (canMount=False) -> walking to {label} (d3={start_d3:.1f}m)")
        try:
            while time.time() - t_start < timeout_sec:
                if is_stop_pressed():
                    return {"ok": False, "reason": "F8_STOP", "min_d3": round(min_d3, 1), "escapes": escapes}
                t = read_telem()
                if not t:
                    time.sleep(0.05)
                    continue
                px, py, pz = t["x"], t["y"], t["z"]
                dx, dy, dz = gx - px, gy - py, gz - pz
                d2d = math.hypot(dx, dz)
                d3 = math.sqrt(dx*dx + dy*dy + dz*dz)
                if d3 < min_d3:
                    min_d3 = d3
                if d3 <= 4.2 or (d2d <= 2.8 and abs(dy) <= 3.0):
                    self.release_all()
                    return {
                        "ok": True, "label": label,
                        "start_d3": round(start_d3, 1), "end_d3": round(d3, 1),
                        "elapsed": round(time.time() - t_start, 2),
                        "dodges": dodges, "roof_holds": 0, "escapes": escapes,
                        "end_pos": [round(px, 2), round(py, 2), round(pz, 2)],
                    }
                rays = t.get("rays", {"F": 35.0, "FL": 35.0, "FR": 35.0, "UP": 35.0, "DN": 3.0})
                bias = 0.0
                if rays["F"] <= 7.0:
                    bias = 55.0 if rays["FR"] >= rays["FL"] else -55.0
                    dodges += 1
                elif rays["FL"] <= 3.5 and rays["FR"] > 7.0:
                    bias = 30.0
                    dodges += 1
                elif rays["FR"] <= 3.5 and rays["FL"] > 7.0:
                    bias = -30.0
                    dodges += 1

                desired = math.degrees(math.atan2(dx, dz))
                err = wrap_deg(desired + bias - t["yaw"])
                if abs(err) > 3.5:
                    move_mouse_rel(max(-60.0, min(60.0, err * self.px_per_deg * 0.55)), 0)
                self.hold("forward", abs(err) < 60.0)

                now = time.time()
                if (dy > 0.6 or rays["F"] <= 7.0) and (now - last_jump_t >= 1.1):
                    tap_key("ascend", 0.09)  # Space to jump over curbs/stairs/fences
                    last_jump_t = now

                if now - last_prog_t >= 1.8:
                    moved = math.dist((px, py, pz), last_prog_pos)
                    if moved < 1.2:
                        escapes += 1
                        turn_dir = 1.0 if rays["FR"] >= rays["FL"] else -1.0
                        log(f"  [WALK STUCK #{escapes}] back + turn({turn_dir*85:+.0f}) + jump | rays={rays}")
                        self.release_all()
                        self.hold("back", True); time.sleep(0.75); self.hold("back", False)
                        self.turn_by_deg(turn_dir * 85.0, steps=6)
                        self.hold("forward", True); tap_key("ascend", 0.09); time.sleep(0.85); self.hold("forward", False)
                    t_a = read_telem()
                    if t_a:
                        last_prog_pos = (t_a["x"], t_a["y"], t_a["z"])
                    last_prog_t = time.time()
                time.sleep(0.08)
            return {"ok": False, "reason": "TIMEOUT", "label": label, "start_d3": round(start_d3, 1), "min_d3": round(min_d3, 1), "dodges": dodges, "roof_holds": 0, "escapes": escapes}
        finally:
            self.release_all()

    def fly_to(self, label, goal_xyz, cruise_y=None, timeout_sec=32.0):
        gx, gy, gz = goal_xyz
        write_target(f"{gx:.2f},{gy:.2f},{gz:.2f}")
        time.sleep(0.18)

        t_pre = read_telem()
        ground_only = bool(t_pre and (t_pre.get("worldId") in (200,)))
        if ground_only:
            return self.walk_to(label, goal_xyz, timeout_sec=max(timeout_sec, 45.0))

        self.ensure_flying()
        t_after_m = read_telem()
        if t_after_m and (not t_after_m.get("mounted")) and (not is_in_battle(t_after_m)):
            if t_after_m.get("canMount", True):
                log(f"  [MOUNT] 上坐骑未成功但当前允许骑乘 -> 轻移脱开障碍后重试一次...")
                tap_key("back", 0.35)
                time.sleep(0.2)
                self.ensure_flying()
                t_after_m = read_telem()
        if t_after_m and (not t_after_m.get("mounted")) and (not is_in_battle(t_after_m)):
            log(f"  [MOUNT] 无法召唤坐骑 (worldId={t_after_m.get('worldId')}) -> 自动切换步行模式")
            return self.walk_to(label, goal_xyz, timeout_sec=max(timeout_sec, 45.0))

        t_start = time.time()
        last_prog_t = t_start
        last_log_t = 0.0
        t_init = read_telem()
        if not t_init:
            return {"ok": False, "reason": "no_telemetry"}
        last_prog_pos = (t_init["x"], t_init["y"], t_init["z"])
        start_d3 = math.dist(last_prog_pos, goal_xyz)
        dodges, roof_holds, escapes = 0, 0, 0
        min_d3 = start_d3
        boost_y = None
        grace_used = False
        cur_timeout = timeout_sec

        try:
            while True:
                if time.time() - t_start >= cur_timeout:
                    if (not grace_used) and min_d3 < 18.0:
                        grace_used = True
                        cur_timeout += 12.0
                        log(f"  [FLY] 距离目标仅 {min_d3:.1f}m，延长 12s 收尾...")
                    else:
                        break
                if is_stop_pressed():
                    return {"ok": False, "reason": "F8_STOP", "min_d3": round(min_d3, 1), "escapes": escapes}
                t = read_telem()
                if not t:
                    time.sleep(0.05)
                    continue

                px, py, pz = t["x"], t["y"], t["z"]
                if px == 0.0 and py == 0.0 and pz == 0.0:
                    time.sleep(0.05)
                    continue
                if not t.get("mounted"):
                    log(f"  [MID-FLIGHT] Dismounted! (inBattle={t.get('inBattle')}, canMount={t.get('canMount')}) -> recovering...")
                    self.release_all()
                    if is_in_battle(t) and not t.get("canMount", True):
                        self.disengage_combat(max_sec=20.0)
                    self.ensure_flying()
                    last_prog_t = time.time()
                    t_re = read_telem()
                    if t_re:
                        last_prog_pos = (t_re["x"], t_re["y"], t_re["z"])
                    continue
                yaw = t["yaw"]
                rays = t["rays"]
                los_clear = t.get("losClear", False)

                dx, dy, dz = gx - px, (gy + 1.5) - py, gz - pz
                d2d = math.hypot(dx, dz)
                d3d = math.sqrt(dx * dx + dy * dy + dz * dz)
                if d3d < min_d3:
                    min_d3 = d3d

                if d3d <= CONFIG["arrive_radius_3d"] or (d2d <= CONFIG["arrive_radius_2d"] and abs(dy) <= 3.5):
                    return {
                        "ok": True, "label": label,
                        "start_d3": round(start_d3, 1), "end_d3": round(d3d, 1),
                        "elapsed": round(time.time() - t_start, 2),
                        "dodges": dodges, "roof_holds": roof_holds, "escapes": escapes,
                        "end_pos": [px, py, pz],
                    }

                desired_yaw = math.degrees(math.atan2(dx, dz))
                yaw_bias = 0.0
                if rays["F"] <= 7.0:
                    dodges += 1
                    yaw_bias = 55.0 if rays["FR"] >= rays["FL"] else -55.0
                elif not los_clear and rays["F"] <= 14.0:
                    dodges += 1
                    yaw_bias = 38.0 if rays["FR"] >= rays["FL"] else -38.0
                elif rays["FL"] <= 7.0 and rays["FR"] > rays["FL"]:
                    dodges += 1
                    yaw_bias = 30.0
                elif rays["FR"] <= 7.0 and rays["FL"] > rays["FR"]:
                    dodges += 1
                    yaw_bias = -30.0

                target_y = (gy + 1.5) if (los_clear or d2d < 18.0 or cruise_y is None) else cruise_y

                # Persistent altitude boost after low-wall/ridge stuck escape so we fly over instead of dropping back into it
                if boost_y is not None and d2d >= 18.0:
                    target_y = max(target_y, boost_y)

                # Adaptive ridge/cliff climb: if blocked ahead while sky above is wide open, climb over the ridge
                if not los_clear and d2d >= 20.0 and rays["F"] <= 14.0 and rays["UP"] >= 20.0:
                    target_y = max(target_y, py + 12.0)

                # Boss aggro no-fly floor: fly high over Boss arenas to avoid combat dismount
                boss_y, climb_before_boss = boss_safe_floor(t.get("worldId", 100), px, pz, gx, gz)
                if boss_y is not None and boss_y > target_y:
                    target_y = boss_y

                y_err = target_y - py

                yaw_err = wrap_deg((desired_yaw + yaw_bias) - yaw)
                # Avoid wild yaw spinning when descending straight down directly overhead
                if abs(yaw_err) > 2.5 and not (d2d < 3.5 and abs(y_err) > 6.0):
                    mdx = max(-55.0, min(55.0, yaw_err * self.px_per_deg * 0.45))
                    move_mouse_rel(mdx, 0)

                # Hold forward only when facing target AND not needing pure vertical climb/descent
                need_vert_climb = (
                    (climb_before_boss and y_err > 5.0)
                    or (y_err > 12.0 and rays["F"] <= 14.0 and rays["UP"] >= 14.0)
                    or (not los_clear and y_err > 20.0 and rays["UP"] >= 20.0)
                )
                need_vert_land = (d2d < 10.0 and abs(y_err) > 3.2)
                self.hold("forward", abs(yaw_err) < 55.0 and not need_vert_climb and not need_vert_land)

                if rays["UP"] <= 7.0 and rays["FL"] <= 7.0 and rays["FR"] <= 7.0 and rays["DN"] >= 7.0:
                    self.hold("ascend", False)
                    self.hold("descend", True)
                elif y_err > 2.2:
                    if rays["UP"] <= 7.0:
                        roof_holds += 1
                        self.hold("ascend", False)
                        self.hold("descend", False)
                    else:
                        self.hold("ascend", True)
                        self.hold("descend", False)
                elif y_err < -2.2:
                    if rays["DN"] <= 3.0 and d2d < 16.0 and py > gy + 5.0:
                        self.hold("ascend", False)
                        self.hold("descend", False)
                        move_mouse_rel(40, 0)
                    else:
                        self.hold("ascend", False)
                        self.hold("descend", True)
                else:
                    self.hold("ascend", False)
                    self.hold("descend", False)

                now = time.time()
                if now - last_log_t >= 0.5:
                    last_log_t = now
                    log(f"  pos=({px:.1f},{py:.1f},{pz:.1f}) d3={d3d:.1f}m yaw={yaw:.0f} err={yaw_err:+.0f} bias={yaw_bias:+.0f} los={los_clear} fly={t.get('flying')} rays=F:{rays['F']:.0f}/FL:{rays['FL']:.0f}/FR:{rays['FR']:.0f}/UP:{rays['UP']:.0f}/DN:{rays['DN']:.0f}")

                if now - last_prog_t >= 1.5:
                    moved = math.dist((px, py, pz), last_prog_pos)
                    moved_2d = math.hypot(px - last_prog_pos[0], pz - last_prog_pos[2])
                    roof_yoyo = (moved_2d < 1.5 and rays["UP"] <= 14.0 and y_err > 5.0)
                    if moved < 1.5 or roof_yoyo:
                        escapes += 1
                        if d2d >= 15.0 and rays["UP"] >= 20.0:
                            boost_y = max(boost_y or 0.0, py + 15.0)
                        self.stuck_escape(rays, escapes)
                    t_after = read_telem()
                    if t_after:
                        last_prog_pos = (t_after["x"], t_after["y"], t_after["z"])
                    last_prog_t = time.time()

                time.sleep(0.08)

            return {"ok": False, "reason": "TIMEOUT", "label": label, "start_d3": round(start_d3, 1), "min_d3": round(min_d3, 1), "dodges": dodges, "roof_holds": roof_holds, "escapes": escapes}
        finally:
            self.release_all()

    def verify_chest_interact(self, label, chest_xyz, is_mimic=False, max_sec=14.0, allow_open=False, live_id=None):
        """Approach a spawned chest, brake to zero momentum, select '宝箱' via directional wheel scroll,
        and when allow_open=True & not is_mimic, press F and verify against live_daily_chests.json (up to 3 rounds).
        HARD GUARD: NEVER opens a mimic (is_mimic=True always forces allow_open=False)."""
        if is_mimic:
            allow_open = False  # ABSOLUTE SAFETY GUARD: never open mimics!
        gx, gy, gz = chest_xyz
        scrolled = 0
        prompt_seen = False
        selected_ok = False
        opened = False
        open_tries = 0
        last_inter = {}
        live_path = os.path.join(STATE_DIR, "live_daily_chests.json")

        def wait_brake(max_wait=0.65):
            """Cancel mount auto-forward and let momentum decay so we do not drift past the chest before pressing F."""
            self.release_all()
            t_b0 = read_telem()
            if t_b0 and t_b0.get("mounted"):
                self.cancel_auto_forward()
            t_prev = read_telem()
            tb0 = time.time()
            while time.time() - tb0 < max_wait and not is_stop_pressed():
                time.sleep(0.14)
                t_cur = read_telem()
                if t_prev and t_cur:
                    mv = math.dist((t_cur["x"], t_cur["y"], t_cur["z"]),
                                   (t_prev["x"], t_prev["y"], t_prev["z"]))
                    if mv < 0.22:
                        break
                t_prev = t_cur

        def approach_for_prompt(budget_sec=6.0, allow_dismount=True):
            nonlocal last_inter
            ta0 = time.time()
            # Phase A: Mounted fine descent & nudge
            while time.time() - ta0 < min(budget_sec, 5.5):
                if is_stop_pressed():
                    return False
                t = read_telem()
                if not t:
                    time.sleep(0.06)
                    continue
                inter = t.get("interact", {})
                last_inter = inter
                if has_chest_prompt(inter):
                    wait_brake(0.60)
                    t_st = read_telem()
                    if t_st and has_chest_prompt(t_st.get("interact", {})):
                        last_inter = t_st["interact"]
                        return True
                    # Drifted past chest while braking -> continue nudging back!
                    continue
                px, py, pz = t["x"], t["y"], t["z"]
                dx, dy, dz = gx - px, gy - py, gz - pz
                d2d = math.hypot(dx, dz)
                dn = t.get("rays", {}).get("DN", 35.0)
                if d2d > 1.2:
                    desired = math.degrees(math.atan2(dx, dz))
                    err = wrap_deg(desired - t["yaw"])
                    if abs(err) > 4.0:
                        move_mouse_rel(max(-45.0, min(45.0, err * self.px_per_deg * 0.45)), 0)
                    self.hold("forward", abs(err) < 42.0)
                else:
                    self.hold("forward", False)
                if py > gy + 0.4 and dn > 3.0:
                    self.hold("descend", True)
                    self.hold("ascend", False)
                elif py < gy - 0.8:
                    self.hold("descend", False)
                    self.hold("ascend", True)
                else:
                    self.hold("descend", False)
                    self.hold("ascend", False)
                if d2d <= 1.8 and abs(dy) <= 1.5:
                    wait_brake(0.55)
                    t2 = read_telem()
                    if t2 and has_chest_prompt(t2.get("interact", {})):
                        last_inter = t2["interact"]
                        return True
                time.sleep(0.08)
            self.release_all()

            # Phase B: Safely dismount to walk closer only if near ground/ledge (DN <= 3.5 & |py - gy| <= 2.5)
            if allow_dismount and not is_stop_pressed():
                t = read_telem()
                dn_now = t.get("rays", {}).get("DN", 35.0) if t else 35.0
                dy_now = abs(t["y"] - gy) if t else 99.0
                if t and dn_now <= 3.5 and dy_now <= 2.5:
                    if t.get("mounted"):
                        tap_key("mount", 0.08)
                        time.sleep(0.65)
                    t_walk = time.time()
                    while time.time() - t_walk < 3.5 and not is_stop_pressed():
                        t = read_telem()
                        if not t:
                            time.sleep(0.06)
                            continue
                        inter = t.get("interact", {})
                        last_inter = inter
                        if has_chest_prompt(inter):
                            self.release_all()
                            time.sleep(0.20)
                            t_st = read_telem()
                            if t_st and has_chest_prompt(t_st.get("interact", {})):
                                last_inter = t_st["interact"]
                                return True
                            continue
                        dx, dz = gx - t["x"], gz - t["z"]
                        d2d = math.hypot(dx, dz)
                        if d2d <= 1.2:
                            self.release_all()
                            time.sleep(0.40)
                            t2 = read_telem()
                            if t2 and has_chest_prompt(t2.get("interact", {})):
                                last_inter = t2["interact"]
                                return True
                            break
                        desired = math.degrees(math.atan2(dx, dz))
                        err = wrap_deg(desired - t["yaw"])
                        if abs(err) > 4.0:
                            move_mouse_rel(max(-45.0, min(45.0, err * self.px_per_deg * 0.45)), 0)
                        self.hold("forward", abs(err) < 42.0)
                        time.sleep(0.08)
                    self.release_all()
                else:
                    log(f"  [VERIFY] Skipping mid-air dismount (DN={dn_now:.1f}, |dy|={dy_now:.1f})")
            return False

        def select_chest_option():
            nonlocal scrolled, last_inter
            t = read_telem()
            if not t:
                return False
            last_inter = t.get("interact", {})
            if not has_chest_prompt(last_inter):
                return False
            if is_chest_selected(last_inter):
                return True
            items = last_inter.get("items", [])
            n_opts = max(2, len(items))
            chest_idx = next((i for i, it in enumerate(items) if _is_chest_text(it.get("t", ""))), -1)
            sel_idx = next((i for i, it in enumerate(items) if it.get("s")), -1)
            first_dir = 120 if (chest_idx >= 0 and sel_idx >= 0 and chest_idx < sel_idx) else -120
            for wheel_delta in (first_dir, -first_dir):
                for _ in range(n_opts):
                    prev_sel = last_inter.get("selected", "")
                    scroll_wheel(wheel_delta)
                    scrolled += 1
                    time.sleep(0.24)
                    t = read_telem()
                    if t:
                        last_inter = t.get("interact", {})
                        if is_chest_selected(last_inter):
                            return True
                        if not has_chest_prompt(last_inter) or last_inter.get("selected", "") == prev_sel:
                            break
            return False

        def confirm_radar_gone(press_ts, wait_sec=1.9):
            """Authoritative check: wait for live_daily_chests.json to refresh after press_ts and confirm live_id is gone."""
            if live_id is None:
                return None
            t_poll = time.time()
            saw_fresh = False
            while time.time() - t_poll < wait_sec and not is_stop_pressed():
                try:
                    mtime = os.path.getmtime(live_path) if os.path.exists(live_path) else 0.0
                except OSError:
                    mtime = 0.0
                if mtime >= press_ts + 0.15:
                    saw_fresh = True
                    items = read_live_chests().get("items", [])
                    still_there = any(it.get("id") == live_id for it in items)
                    if not still_there:
                        return True
                time.sleep(0.22)
            if saw_fresh:
                return False
            return None

        try:
            max_rounds = 3 if (allow_open and not is_mimic) else 1
            for rnd in range(1, max_rounds + 1):
                if is_stop_pressed():
                    break
                # On retry round >= 2, first re-check if chest already vanished from radar (2-3s radar scan latency)
                if rnd >= 2 and live_id is not None:
                    if not any(it.get("id") == live_id for it in read_live_chests().get("items", [])):
                        opened = True
                        log(f"  [OPEN] {label} -> OPENED OK (radar confirmed live_id={live_id} gone before retry #{rnd})")
                        break
                # On retry round >= 2, if still mounted and safely near ground/ledge, dismount first so flying state cannot eat F
                if rnd >= 2:
                    t_r = read_telem()
                    if t_r and t_r.get("mounted"):
                        dn_r = t_r.get("rays", {}).get("DN", 35.0)
                        dy_r = abs(t_r["y"] - gy)
                        if dn_r <= 3.5 and dy_r <= 2.5:
                            log(f"  [OPEN] {label} -> retry #{rnd}: dismounting cleanly on ground (DN={dn_r:.1f})")
                            tap_key("mount", 0.08)
                            time.sleep(0.65)

                got_prompt = approach_for_prompt(budget_sec=5.5 if rnd == 1 else 4.0, allow_dismount=True)
                if got_prompt:
                    prompt_seen = True
                else:
                    if rnd == max_rounds:
                        break
                    continue

                if not select_chest_option():
                    selected_ok = False
                    if rnd == max_rounds:
                        break
                    continue

                # Brief stability dwell & STRICT re-check (never blind-press F if drifted away!)
                time.sleep(0.30 if allow_open else 0.80)
                t_chk = read_telem()
                if t_chk and is_chest_selected(t_chk.get("interact", {})):
                    last_inter = t_chk["interact"]
                    selected_ok = True
                else:
                    last_inter = t_chk.get("interact", {}) if t_chk else {}
                    selected_ok = False
                    log(f"  [OPEN] {label} -> prompt lost during dwell (sel='{last_inter.get('selected','')}'), re-approaching...")
                    continue

                if not (allow_open and not is_mimic):
                    break  # Verify-only mode or mimic guard

                # Press F while strictly verified on '宝箱'
                open_tries += 1
                press_ts = time.time()
                log(f"  [OPEN] {label} -> pressing F (round #{rnd}, selected='{last_inter.get('selected','')}')")
                tap_key("interact", 0.08)
                time.sleep(0.65)

                t_after = read_telem()
                inter_after = t_after.get("interact", {}) if t_after else {}
                last_inter = inter_after

                if live_id is not None:
                    gone = confirm_radar_gone(press_ts, wait_sec=2.6)
                    if gone is True:
                        opened = True
                        log(f"  [OPEN] {label} -> OPENED OK (radar confirmed live_id={live_id} gone, tries={open_tries})")
                        time.sleep(0.30)
                        break
                    elif gone is False:
                        log(f"  [OPEN] {label} -> F pressed (round #{rnd}) but live_id={live_id} STILL in radar! Retrying...")
                        continue
                    # Fallback if live_daily_chests.json did not refresh (e.g., old mod)
                    if not has_chest_prompt(inter_after):
                        opened = True
                        log(f"  [OPEN] {label} -> OPENED OK (prompt cleared, tries={open_tries})")
                        time.sleep(0.35)
                        break
                else:
                    if not has_chest_prompt(inter_after):
                        opened = True
                        log(f"  [OPEN] {label} -> OPENED OK (prompt cleared, tries={open_tries})")
                        time.sleep(0.35)
                        break
        finally:
            self.release_all()

        # Final authoritative radar check in case chest vanished right after last retry loop ended
        if allow_open and (not is_mimic) and (not opened) and live_id is not None and open_tries > 0:
            if not any(it.get("id") == live_id for it in read_live_chests().get("items", [])):
                opened = True
                log(f"  [OPEN] {label} -> OPENED OK (final radar check confirmed live_id={live_id} gone)")

        t_end = read_telem()
        end_d3 = round(math.dist((t_end["x"], t_end["y"], t_end["z"]), chest_xyz), 2) if t_end else -1.0
        tag = "OPEN" if allow_open else "VERIFY"
        log(f"  [{tag}] {label} mimic={is_mimic} prompt_seen={prompt_seen} selected_ok={selected_ok} opened={opened} tries={open_tries} scrolled={scrolled} d3={end_d3}m interact={last_inter}")
        return {
            "spawned": True,
            "is_mimic": is_mimic,
            "prompt_seen": prompt_seen,
            "interact_ok": selected_ok,
            "opened": opened,
            "open_tries": open_tries,
            "scrolled": scrolled,
            "verify_d3": end_d3,
            "interact": last_inter,
        }

    def pickup_egg(self, label, egg_xyz, live_id, max_attempts=3):
        """
        Dedicated egg pickup state machine:
        1. Mounted state has NO egg prompt -> must land safely and actively press T to dismount.
        2. Ground micro-approach until egg interact prompt ('蛋' / '神秘的蛋' / '奇波') appears & is selected.
        3. Short-press F -> detect & click-dismiss the full-screen '获得！' reward popup (inGameplay == False).
        4. Verify live_id disappeared from live_eggs.json; if aggroed, disengage combat.
        5. Up to max_attempts (default 3) dismount/approach cycles before skipping.
        """
        gx, gy, gz = egg_xyz
        self.release_all()
        time.sleep(0.12)

        def is_egg_gone():
            d = read_live_eggs()
            return match_live_egg(egg_xyz, d, max_dist=6.0, live_id=live_id) is None

        if is_egg_gone():
            log(f"  [EGG] {label} 已不在雷达列表中，跳过")
            return {"picked": True, "already_gone": True, "attempts": 0}

        def wait_egg_gone(press_ts, timeout_s=2.6):
            t_w0 = time.time()
            while time.time() - t_w0 < timeout_s and not is_stop_pressed():
                try:
                    if os.path.exists(LIVE_EGGS_PATH) and os.path.getmtime(LIVE_EGGS_PATH) > press_ts:
                        if is_egg_gone():
                            return True
                except Exception:
                    pass
                time.sleep(0.15)
            return is_egg_gone()

        def is_popup_open(tp):
            if not tp:
                return False
            if tp.get("uiPopup") is True:
                return True
            if tp.get("inGameplay") is False:
                return True
            if tp.get("cursorVis") is True and not tp.get("bigmap", {}).get("open", False) and not tp.get("mount", {}).get("wheelOpen", False):
                return True
            return False

        def dismiss_reward_popup():
            """Wait for & click-dismiss the full-screen '获得！' egg reward overlay."""
            popup_seen = False
            popup_ui = ""
            t_p0 = time.time()
            while time.time() - t_p0 < 2.6 and not is_stop_pressed():
                tp = read_telem()
                if is_popup_open(tp):
                    popup_seen = True
                    popup_ui = f"pages={tp.get('uiPages','')} cursor={tp.get('cursorVis')} inGame={tp.get('inGameplay')}"
                    log(f"  [EGG POPUP] 检测到获得弹窗 ({popup_ui}) -> 等待淡入并点击关闭")
                    break
                time.sleep(0.08)

            if popup_seen:
                time.sleep(0.65)  # wait past reveal animation so click registers
                for clk in range(1, 9):
                    if is_stop_pressed():
                        break
                    tp = read_telem()
                    if tp and not is_popup_open(tp):
                        log(f"  [EGG POPUP] 弹窗已关闭 (clicks={clk - 1})")
                        break
                    sw = int((tp or {}).get("bigmap", {}).get("sw") or 1920)
                    sh = int((tp or {}).get("bigmap", {}).get("sh") or 1080)
                    click_unity_pt(self.hwnd, sw * 0.5, sh * 0.82, sw, sh)
                    time.sleep(0.50)
                time.sleep(0.35)
            return popup_seen, popup_ui

        def align_over_egg_airborne(target_r=0.85, max_sec=6.5):
            """Precise 2D (X, Z) airborne alignment directly over the egg nest before vertical drop."""
            ta0 = read_telem()
            if not ta0 or not ta0.get("mounted"):
                return
            self.cancel_auto_forward()
            self.release_all()
            d2_init = math.hypot(gx - ta0["x"], gz - ta0["z"])
            if d2_init <= target_r:
                log(f"  [EGG ALIGN] 已在蛋巢正上方 (d2d={d2_init:.2f}m, dy={ta0['y']-gy:+.1f}m)")
                return
            # Lift slightly above nest rim if too low so horizontal nudges don't snag on rocks/nest walls
            if ta0["y"] < gy + 1.5 and ta0.get("rays", {}).get("UP", 35.0) > 3.5:
                self.hold("ascend", True)
                t_up0 = time.time()
                while time.time() - t_up0 < 1.2 and not is_stop_pressed():
                    tu = read_telem()
                    if not tu or not tu.get("mounted") or tu["y"] >= gy + 2.2 or tu.get("rays", {}).get("UP", 35.0) <= 3.2:
                        break
                    time.sleep(0.06)
                self.hold("ascend", False)

            log(f"  [EGG ALIGN] 空中2D精确定位蛋巢正上方 (当前 d2d={d2_init:.2f}m -> 目标 <={target_r:.2f}m)...")
            t_adj0 = time.time()
            try:
                while time.time() - t_adj0 < max_sec and not is_stop_pressed():
                    ta = read_telem()
                    if not ta or not ta.get("mounted"):
                        break
                    dx, dz = gx - ta["x"], gz - ta["z"]
                    d2 = math.hypot(dx, dz)
                    dy = ta["y"] - gy
                    if d2 <= target_r:
                        self.hold("forward", False)
                        time.sleep(0.18)
                        ta_end = read_telem() or ta
                        d2_end = math.hypot(gx - ta_end["x"], gz - ta_end["z"])
                        log(f"  [EGG ALIGN] 对准完成，准备垂直落巢 (d2d={d2_end:.2f}m, dy={ta_end['y']-gy:+.1f}m)")
                        return
                    # Keep altitude in a clean 1.5m..6.5m band above the egg
                    if dy > 6.5 and ta.get("rays", {}).get("DN", 35.0) > 4.0:
                        self.hold("descend", True)
                        time.sleep(0.14)
                        self.hold("descend", False)
                    elif dy < 1.0 and d2 > 1.8 and ta.get("rays", {}).get("UP", 35.0) > 3.5:
                        self.hold("ascend", True)
                        time.sleep(0.14)
                        self.hold("ascend", False)

                    dyaw = wrap_deg(math.degrees(math.atan2(dx, dz)) - ta["yaw"])
                    if abs(dyaw) > 3.5:
                        move_mouse_rel(max(-42.0, min(42.0, dyaw * self.px_per_deg * 0.45)), 0)
                    yaw_gate = 24.0 if d2 > 2.5 else 14.0
                    if abs(dyaw) < yaw_gate:
                        if d2 > 4.0:
                            pulse, pause = 0.24, 0.06
                        elif d2 > 2.0:
                            pulse, pause = 0.13, 0.10
                        else:
                            pulse, pause = 0.06, 0.12
                        self.hold("forward", True)
                        time.sleep(pulse)
                        self.hold("forward", False)
                        time.sleep(pause)
                    else:
                        time.sleep(0.05)
            finally:
                self.hold("forward", False)
                self.hold("ascend", False)
                self.hold("descend", False)
                self.cancel_auto_forward()
            ta_fin = read_telem()
            if ta_fin:
                d2_fin = math.hypot(gx - ta_fin["x"], gz - ta_fin["z"])
                log(f"  [EGG ALIGN] 空中2D对准结束 (d2d={d2_fin:.2f}m, dy={ta_fin['y']-gy:+.1f}m)")

        def wait_post_pickup_lock(min_sec=2.4, max_sec=4.5):
            # Wait out post-pickup animation lock (canMount briefly becomes False during pickup/aftercast)
            t_lock0 = time.time()
            while time.time() - t_lock0 < max_sec and not is_stop_pressed():
                t_post = read_telem()
                if not t_post:
                    break
                if is_popup_open(t_post):
                    sw = int(t_post.get("bigmap", {}).get("sw") or 1920)
                    sh = int(t_post.get("bigmap", {}).get("sh") or 1080)
                    click_unity_pt(self.hwnd, sw * 0.5, sh * 0.82, sw, sh)
                    time.sleep(0.45)
                    continue
                if is_in_battle(t_post) and not t_post.get("canMount", True):
                    log("  [EGG] 拾取后触发战斗且无法上坐骑 -> 执行脱战")
                    self.disengage_combat(max_sec=20.0)
                    break
                if t_post.get("canMount", True) and (time.time() - t_lock0 >= min_sec):
                    break
                time.sleep(0.15)

        popup_seen_any = False
        popup_ui_last = ""
        stay_on_ground = False
        extra_nest_picks = 0
        attempt = 1

        while attempt <= max_attempts:
            if is_stop_pressed():
                return {"picked": False, "attempts": attempt - 1, "reason": "F8_STOP"}

            if stay_on_ground:
                log(f"  [EGG] {label} 同窝已先捡到相邻蛋，原地直接走近目标蛋继续拾取...")
                stay_on_ground = False
            elif attempt > 1:
                log(f"  [EGG] {label} 重试第 {attempt}/{max_attempts} 次：重新上坐骑拉高调整落点...")
                self.ensure_flying()
                # Climb until safely above egg altitude (y >= gy + 3.0) before 2D nest alignment
                self.hold("ascend", True)
                t_c0 = time.time()
                while time.time() - t_c0 < 3.0 and not is_stop_pressed():
                    tc = read_telem()
                    if tc and tc["y"] >= gy + 3.0 and (time.time() - t_c0 >= 0.55):
                        break
                    time.sleep(0.08)
                self.hold("ascend", False)
                align_over_egg_airborne(target_r=0.75, max_sec=7.0)
            else:
                # First approach: align 2D directly over the egg nest before dismounting so we drop straight into the nest
                align_over_egg_airborne(target_r=0.85, max_sec=6.5)

            # Step 1: Vertical descent over nest & mandatory active dismount (mounted has NO F prompt!)
            t = read_telem()
            if t and t.get("mounted"):
                self.cancel_auto_forward()
                dn = t.get("rays", {}).get("DN", 35.0)
                dy = t["y"] - gy
                if dn > 2.8 or dy > 1.8:
                    log(f"  [EGG] 垂直下降准备落巢下坐骑 (DN={dn:.1f}, dy={dy:+.1f})...")
                    t_desc0 = time.time()
                    self.hold("descend", True)
                    while time.time() - t_desc0 < 4.0 and not is_stop_pressed():
                        td = read_telem()
                        if not td or not td.get("mounted"):
                            break
                        if td.get("rays", {}).get("DN", 35.0) <= 2.5 or (td["y"] - gy) <= 1.6:
                            break
                        time.sleep(0.06)
                    self.hold("descend", False)
                    time.sleep(0.15)

                log(f"  [EGG] 第 {attempt}/{max_attempts} 次主动按 T 下坐骑...")
                for _dm in range(2):
                    tap_key("mount", 0.08)
                    for _ in range(16):
                        time.sleep(0.1)
                        td = read_telem()
                        if td and not td.get("mounted"):
                            break
                    td = read_telem()
                    if td and not td.get("mounted"):
                        break
                time.sleep(0.25)

            # Step 2: Ground micro-approach until egg prompt appears
            # Note: moving camera alone doesn't rotate the character body; tapping W toward the egg turns the body & triggers the F prompt!
            got_prompt = False
            t_app0 = time.time()
            nudge_idx = 0
            try:
                while time.time() - t_app0 < 7.5 and not is_stop_pressed():
                    t = read_telem()
                    if not t:
                        time.sleep(0.06)
                        continue
                    inter = t.get("interact", {})
                    if has_egg_prompt(inter):
                        self.hold("forward", False)
                        time.sleep(0.10)
                        t_chk = read_telem()
                        if t_chk and has_egg_prompt(t_chk.get("interact", {})):
                            got_prompt = True
                            break
                    px, py, pz = t["x"], t["y"], t["z"]
                    dx, dz = gx - px, gz - pz
                    d2d = math.hypot(dx, dz)
                    desired_yaw = math.degrees(math.atan2(dx, dz))
                    yaw_err = wrap_deg(desired_yaw - t["yaw"])
                    if abs(yaw_err) > 4.0:
                        mdx = max(-48.0, min(48.0, yaw_err * self.px_per_deg * 0.48))
                        move_mouse_rel(mdx, 0)
                        time.sleep(0.05)
                        continue
                    if d2d > 1.5:
                        self.hold("forward", True)
                        if t.get("rays", {}).get("F", 35.0) <= 3.0:
                            tap_key("ascend", 0.08)
                        time.sleep(0.22 if d2d < 3.0 else 0.40)
                        self.hold("forward", False)
                        time.sleep(0.08)
                    else:
                        # Already inside/beside the nest (d2d <= 1.5m): tap W toward egg to face body at it;
                        # if still no prompt (e.g. standing right on top of egg), step back slightly then face forward again.
                        if nudge_idx % 3 == 1:
                            tap_key("back", 0.16)
                            time.sleep(0.08)
                        tap_key("forward", 0.14)
                        nudge_idx += 1
                        time.sleep(0.16)
            finally:
                self.hold("forward", False)

            if not got_prompt:
                t_now = read_telem()
                d_now = math.dist((t_now["x"], t_now["y"], t_now["z"]), egg_xyz) if t_now else -1.0
                log(f"  [EGG] 第 {attempt}/{max_attempts} 次未检测到蛋交互提示 (d3d={d_now:.1f}m, interact={(t_now or {}).get('interact', {}).get('items', [])})")
                attempt += 1
                continue

            # Ensure egg row is selected if multiple interactive items are present
            t_sel = read_telem()
            inter_sel = (t_sel or {}).get("interact", {})
            if not is_egg_selected(inter_sel) and inter_sel.get("count", 0) > 1:
                for _ in range(min(inter_sel.get("count", 1) + 2, 6)):
                    scroll_wheel(-120)
                    time.sleep(0.16)
                    t_sel = read_telem()
                    if t_sel and is_egg_selected(t_sel.get("interact", {})):
                        break

            # Step 3: Short-press F and dismiss '获得！' popup
            press_ts = time.time()
            log(f"  [EGG] {label} -> 短按 F 拾取 (attempt #{attempt}/{max_attempts})")
            tap_key("interact", 0.08)

            p_seen, p_ui = dismiss_reward_popup()
            if p_seen:
                popup_seen_any = True
                popup_ui_last = p_ui
            else:
                t_fb = read_telem()
                if t_fb and not has_egg_prompt(t_fb.get("interact", {})):
                    sw = int(t_fb.get("bigmap", {}).get("sw") or 1920)
                    sh = int(t_fb.get("bigmap", {}).get("sh") or 1080)
                    click_unity_pt(self.hwnd, sw * 0.5, sh * 0.82, sw, sh)
                    time.sleep(0.4)

            # Step 4: Authoritative check against live_eggs.json
            if wait_egg_gone(press_ts, timeout_s=2.6):
                log(f"  [EGG OK] {label} 拾取成功！(attempt={attempt}, popup={popup_seen_any})")
                wait_post_pickup_lock(min_sec=2.4, max_sec=4.5)
                return {
                    "picked": True,
                    "attempts": attempt,
                    "popup_seen": popup_seen_any,
                    "popup_ui": popup_ui_last,
                }
            elif p_seen and extra_nest_picks < 3:
                extra_nest_picks += 1
                log(f"  [EGG] {label} 触发了获得弹窗但目标 ID 仍在列表中（同窝先捡到了相邻蛋 #{extra_nest_picks}），等待动画结束后原地继续")
                wait_post_pickup_lock(min_sec=2.0, max_sec=4.0)
                stay_on_ground = True
                continue
            else:
                log(f"  [EGG] {label} 第 {attempt}/{max_attempts} 次按 F 后蛋仍在雷达列表中")
                attempt += 1

        log(f"  [EGG SKIP] {label} 连续 {max_attempts} 次拾取未成功，跳过该蛋")
        return {
            "picked": False,
            "attempts": max_attempts,
            "popup_seen": popup_seen_any,
            "reason": "3_STRIKES_SKIP",
        }

    def on_arrive_chest(self, chest_info, is_mimic=False, allow_open=False):
        """Extensible arrival hook. Locked off unless allow_open=True (never opens during verification!)."""
        if not allow_open:
            return
        if is_mimic:
            tap_key("skill_e", 0.1)
            time.sleep(0.6)
        tap_key("interact", 0.08)


if __name__ == "__main__":
    disable_console_quick_edit()
    import argparse
    ap = argparse.ArgumentParser(description="蓝色星原 自动日常宝箱巡航/开箱脚本 (零写内存)")
    ap.add_argument("--region", type=str, default=None, help="选择区域: all(全选三图自动跨图), all2(双图:山谷+弗利斯), valley(新芽山谷/100), fls(弗利斯城邦/101), village(夏露露村/200)")
    ap.add_argument("--plan", type=str, default=None, help="自定义 JSON 路线文件路径 (优先于 --region)")
    ap.add_argument("--out", type=str, default=None, help="自定义 JSONL 结果路径 (默认自动存入 logs/)")
    ap.add_argument("--open-chests", action="store_true", help="开启真宝箱交互模式（自动按 F 开真宝箱，严格跳过宝箱怪）")
    ap.add_argument("--verify-interact", action="store_true", help="仅校验交互提示与滚轮选中，绝不按 F 开箱")
    ap.add_argument("--radar-only", action="store_true", help="仅跑雷达检测到的今日已刷新真宝箱（省约40%%时间，自动排除宝箱怪）")
    ap.add_argument("--mount-slot", type=int, default=CONFIG["cruise_mount_slot"], choices=range(1, 9), help="巡航坐骑轮盘槽位 (1..8，默认 1，推荐放森彩灵蝶/怯影之翼)")
    ap.add_argument("--stop-key", type=str, default="F8", help="自定义紧急停止快捷键 (支持 F1-F12 / END / PAUSE / HOME / INSERT / DELETE，默认 F8)")
    ap.add_argument("--log-retain-days", type=int, default=CONFIG["log_retain_days"], help="日志保留天数 (默认 7 天，0=永久保留)")
    ap.add_argument("--no-hud", action="store_true", help="关闭前台置顶悬浮急停提示条")
    ap.add_argument("--test-mount-slot", action="store_true", help="仅测试长按 T 切换坐骑槽位后退出")
    ap.add_argument("--sample-per-region", type=int, default=0, help="抽样测试模式：每张图随机抽 N 个点（含对应传送点）跑测跨图与寻路，0=正常全跑")
    ap.add_argument("--eggs", action="store_true", help="奇波蛋自动拾取模式（动态读取雷达 live_eggs.json，主动下坐骑短按 F 拾取并关闭获得弹窗，3次失败自动跳过）")
    ap.add_argument("--egg-tiers", type=str, default="radar", help="捡蛋筛选方式: radar(跟随游戏内雷达当前勾选,默认) 或逗号分隔 r4,rare,elem,normal / all")

    interactive_mode = (len(sys.argv) == 1)
    if interactive_mode:
        if not bool(ctypes.windll.shell32.IsUserAnAdmin()):
            params = "" if IS_FROZEN else f'"{os.path.abspath(__file__)}"'
            ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, EXE_DIR, 1)
            sys.exit(0)
        os.system("title ChestRunner v1.2.1")
        print("========================================================")
        print("  蓝色星原：旅谣 自动日常宝箱工具 v1.2.1")
        print("  零写内存｜配合 world.radar.beta v1.2.0+")
        print("  推荐 1 号位放置飞行坐骑：森彩灵蝶 / 怯影之翼")
        print("========================================================")
        print()
        print("[1] 请选择区域（支持全自动跨大地图切换）：")
        print("    1 - 一键全选三图（新芽山谷 + 弗利斯城邦 + 夏露露村，自动跨图）[默认]")
        print("    2 - 全选双图（新芽山谷 + 弗利斯城邦，自动跨图）")
        print("    3 - 仅新芽山谷 (WorldId=100, 47点位)")
        print("    4 - 仅弗利斯城邦 (WorldId=101, 49地表点位)")
        print("    5 - 仅夏露露村 (WorldId=200, 3点位)")
        reg_in = input("请输入序号 [默认 1]: ").strip() or "1"
        args = ap.parse_args([])
        if reg_in == "2":
            args.region = "all2"
        elif reg_in == "3":
            args.region = "valley"
        elif reg_in == "4":
            args.region = "fls"
        elif reg_in == "5":
            args.region = "village"
        else:
            args.region = "all"

        print()
        print("[2] 请选择运行模式：")
        print("    1 - 正式开真宝箱（自动按 F 开真宝箱，严格跳过宝箱怪）")
        print("    2 - 仅巡检测试（飞到点位校验交互，绝不按 F 开箱）")
        print("    3 - 自动捡奇波蛋（动态读取雷达蛋点，主动下坐骑短按 F + 关弹窗，3次失败跳过）")
        mode_in = input("请输入序号 [默认 1]: ").strip() or "1"
        if mode_in == "3":
            args.eggs = True
            args.open_chests = False
            args.verify_interact = False
            if args.region == "all":
                args.region = "all2"  # 捡蛋默认跑双大地图（新芽山谷 + 弗利斯城邦）
            print()
            print("[3] 请选择捡蛋筛选方式：")
            print("    1 - 跟随游戏内雷达当前勾选（推荐，面板勾了什么蛋就只捡什么蛋，支持单选元素）[默认]")
            print("    2 - R4 + 稀有蛋 + 全部属性蛋（跳过普通蛋）")
            print("    3 - 仅 R4 + 稀有蛋（高价值速刷）")
            print("    4 - 全部奇波蛋（含普通蛋）")
            tier_in = input("请输入序号 [默认 1]: ").strip() or "1"
            if tier_in == "2":
                args.egg_tiers = "r4,rare,elem"
            elif tier_in == "3":
                args.egg_tiers = "r4,rare"
            elif tier_in == "4":
                args.egg_tiers = "all"
            else:
                args.egg_tiers = "radar"
        elif mode_in == "2":
            args.verify_interact = True
            args.open_chests = False
            print()
            print("[3] 请选择路线方式：")
            print("    1 - 仅跑雷达今日已刷真宝箱（推荐，省约40%时间）")
            print("    2 - 全点位巡检（飞遍区域内全部固定刷新点）")
            rad_in = input("请输入序号 [默认 1]: ").strip() or "1"
            args.radar_only = (rad_in != "2")
        else:
            args.open_chests = True
            args.verify_interact = False
            print()
            print("[3] 请选择路线方式：")
            print("    1 - 仅跑雷达今日已刷真宝箱（推荐，省约40%时间）")
            print("    2 - 全点位巡检（飞遍区域内全部固定刷新点）")
            rad_in = input("请输入序号 [默认 1]: ").strip() or "1"
            args.radar_only = (rad_in != "2")

        print()
        ms_in = input("请输入飞行坐骑（森彩灵蝶/怯影之翼）所在轮盘槽位 1~8 [默认 1]: ").strip() or "1"
        args.mount_slot = int(ms_in) if ms_in.isdigit() and 1 <= int(ms_in) <= 8 else 1

        sk_in = input("请设置紧急停止快捷键 (如 F8 / F9 / F10 / END / PAUSE) [默认 F8]: ").strip() or "F8"
        args.stop_key = sk_in

        ld_in = input("请输入日志保留天数 (0=永久保留) [默认 7]: ").strip() or "7"
        args.log_retain_days = int(ld_in) if ld_in.isdigit() else 7

        stop_name_preview, _ = resolve_stop_key(args.stop_key)
        reg_cn_map = {"valley": "新芽山谷", "fls": "弗利斯城邦", "village": "夏露露村", "all2": "双图自动连跑(山谷+弗利斯)", "all": "三图自动连跑(山谷+弗利斯+夏露露村)"}
        print()
        print("--------------------------------------------------------")
        _m_txt = f"自动捡蛋({args.egg_tiers})" if args.eggs else ("正式开真宝箱(跳过宝箱怪)" if args.open_chests else "仅巡检测试(不开箱)")
        _r_txt = "雷达实时蛋点动态聚类" if args.eggs else ("雷达精选今日真宝箱" if args.radar_only else "全点位巡检")
        print(f"  区域: {reg_cn_map.get(args.region, args.region)} | 模式: {_m_txt}")
        print(f"  路线: {_r_txt} | 坐骑: {args.mount_slot} 号位 | 日志保留: {args.log_retain_days} 天")
        print(f"  急停: 运行期间随时按 [{stop_name_preview}] 紧急停止（前台顶部有悬浮提示条）")
        print("--------------------------------------------------------")
        print("3 秒后自动开始...")
        time.sleep(3.0)
    else:
        args = ap.parse_args()

    stop_key_name, stop_vk = resolve_stop_key(args.stop_key)
    CONFIG["stop_vk"] = stop_vk
    CONFIG["cruise_mount_slot"] = args.mount_slot
    CONFIG["log_retain_days"] = args.log_retain_days

    reg_low = str(args.region or "").strip().lower()
    is_all3 = reg_low in ("all", "all3", "全部", "全选", "三图")
    is_all2 = reg_low in ("all2", "双图")
    is_all_regions = is_all3 or is_all2
    region_cfg = None if is_all_regions else (resolve_region(args.region) if args.region else None)
    if args.region and (not is_all_regions) and (not region_cfg):
        print(f"ERR: 未知区域 '{args.region}'，可选: all(三图全选), all2(双图), valley(新芽山谷), fls(弗利斯城邦), village(夏露露村)")
        sys.exit(2)

    run_log, default_jsonl, pruned_cnt = init_run_logs(args.log_retain_days)
    out_jsonl = args.out if args.out else default_jsonl
    open(out_jsonl, "w", encoding="utf-8").close()

    def record_out(obj):
        with open(out_jsonl, "a", encoding="utf-8") as fo:
            fo.write(json.dumps(obj, ensure_ascii=False) + "\n")

    mode_str = f"EGG_PICKUP({args.egg_tiers})" if args.eggs else ("OPEN_REAL_CHESTS(跳过宝箱怪)" if args.open_chests else ("VERIFY_ONLY(不开箱)" if args.verify_interact else "FLIGHT_ONLY"))
    reg_str = ("三图全选(山谷+弗利斯+夏露露村)" if is_all3 else "双图全选(山谷+弗利斯)") if is_all_regions else (f"{region_cfg['name']}(W{region_cfg['world_id']})" if region_cfg else (args.plan or "DEFAULT_TEST"))
    is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    run_t0 = time.time()
    stats = {
        "region": reg_str,
        "mode": mode_str,
        "radar_only": bool(args.radar_only),
        "tp_ok": 0, "tp_fail": 0,
        "fly_ok": 0, "fly_fail": 0,
        "opened_real": 0, "open_fail": 0,
        "skipped_mimic": 0, "unspawned": 0,
        "eggs_picked": 0, "eggs_skipped": 0,
        "stopped_by_hotkey": False,
    }
    hud = None
    log(f"=== ChestRunner v1.2.1 Start (Admin={is_admin}, region={reg_str}, mode={mode_str}, radar_only={args.radar_only}, mount_slot={args.mount_slot}, stop_key={stop_key_name}, log_retain_days={args.log_retain_days}, pruned={pruned_cnt}) ===")
    log(f"[LOGS] text={run_log} | jsonl={out_jsonl}")
    try:
        t_flag_ts = time.time()
        with open(ACTIVE_FLAG, "w", encoding="utf-8") as f:
            f.write("1")
        telem_ready = False
        for _ in range(25):
            time.sleep(0.10)
            if os.path.exists(TELEM_PATH) and os.path.getmtime(TELEM_PATH) >= t_flag_ts - 0.5:
                telem_ready = True
                break
        if not telem_ready:
            log("ERR: 2.5秒内未收到游戏遥测数据！请确认：")
            log("  1) 已在 AzurLuaModLoader 中安装并启用 world.radar.beta v1.2.0+（已运行游戏请先重载一下）；")
            log("  2) 游戏已进入大世界场景（不在标题/加载界面）；")
            log(f"  3) 遥测共享目录: {STATE_DIR}")
            sys.exit(1)
        time.sleep(0.25)

        hwnd = focus_game_window()
        if not hwnd:
            log("ERR: 未找到游戏窗口 (AzurPromilia / 蓝色星原)")
            sys.exit(1)

        if not args.no_hud and not args.test_mount_slot:
            hud = OverlayHUD(hwnd, stop_key_name=stop_key_name)
            hud.start()

        ctrl = ClosedLoopController(hwnd)
        _ACTIVE_CTRL = ctrl
        _ACTIVE_HUD = hud
        start_stop_watcher()
        start_telem = read_telem()
        log(f"[START TELEM] {start_telem}")
        if args.test_mount_slot:
            ok_m = ctrl.select_mount_slot(args.mount_slot)
            log(f"[TEST MOUNT SLOT] target={args.mount_slot} ok={ok_m} telem={read_telem()}")
            sys.exit(0 if ok_m else 1)

        # Build ordered region queue
        if args.plan:
            region_queue = [{"key": "custom", "name": os.path.basename(args.plan), "world_id": None, "plan": args.plan, "exclude_ids": set()}]
        elif is_all_regions:
            cur_wid = start_telem.get("worldId") if start_telem else 100
            base_list = [REGIONS["valley"], REGIONS["fls"], REGIONS["village"]] if is_all3 else [REGIONS["valley"], REGIONS["fls"]]
            # Put current map first so we start immediately without an extra cross-map TP
            cur_first = [r for r in base_list if r["world_id"] == cur_wid]
            others = [r for r in base_list if r["world_id"] != cur_wid]
            region_queue = cur_first + others
            log(f"[ALL REGIONS] 自动跨图排程顺序: {' -> '.join(r['name'] for r in region_queue)}")
        elif region_cfg:
            region_queue = [region_cfg]
        else:
            region_queue = [{"key": "default", "name": "默认测试", "world_id": None, "plan": None, "exclude_ids": set()}]

        calibrated = False
        for r_idx, r_cfg in enumerate(region_queue, 1):
            if is_stop_pressed():
                stats["stopped_by_hotkey"] = True
                log(f"Stopped by {stop_key_name}")
                break

            # Ensure player is in target worldId
            t_cur_w = read_telem()
            cur_wid = t_cur_w.get("worldId") if t_cur_w else None
            if r_cfg["world_id"] and cur_wid != r_cfg["world_id"]:
                if hud:
                    hud.update(f"正在自动切图至【{r_cfg['name']}】...")
                auto_ok = False
                for sw_try in range(2):
                    if is_stop_pressed():
                        break
                    if ctrl.switch_to_region(r_cfg, timeout_sec=30.0):
                        auto_ok = True
                        break
                    log(f"[MAP SWITCH] 自动切图第 {sw_try+1} 次未成功，重试...")
                    time.sleep(0.8)
                if not auto_ok:
                    if is_stop_pressed():
                        stats["stopped_by_hotkey"] = True
                        break
                    msg_wait = f"自动切图未完成，请手动传送至【{r_cfg['name']}】，到位后自动续跑"
                    log(f"[MAP SWITCH] {msg_wait} (按 {stop_key_name} 可结束)")
                    if hud:
                        hud.update(msg_wait, warn=True)
                    try:
                        import winsound
                        winsound.MessageBeep(winsound.MB_ICONASTERISK)
                    except Exception:
                        pass
                    ctrl.release_all()
                    switched = False
                    while not is_stop_pressed():
                        time.sleep(0.5)
                        tw = read_telem()
                        if tw and tw.get("worldId") == r_cfg["world_id"] and tw.get("hasHero"):
                            time.sleep(1.5)
                            switched = True
                            break
                    if not switched:
                        stats["stopped_by_hotkey"] = True
                        log(f"Stopped by {stop_key_name} while waiting for map switch")
                        break
                    focus_game_window()
                    time.sleep(0.5)

            # Load all region teleporters early so both egg clustering and Smart-TP can use them
            region_tps = []
            if r_cfg.get("plan") and os.path.exists(r_cfg["plan"]):
                try:
                    with open(r_cfg["plan"], "r", encoding="utf-8") as _fp_tp:
                        for _x in json.load(_fp_tp):
                            if _x.get("kind") == "TP":
                                region_tps.append((
                                    _x["label"],
                                    tuple(_x["xyz"]),
                                    tuple(_x["icon_xyz"]) if _x.get("icon_xyz") else None,
                                ))
                except Exception:
                    pass

            if args.eggs:
                live_eggs_init = read_live_eggs()
                if r_cfg["world_id"] and live_eggs_init.get("worldId") != r_cfg["world_id"]:
                    for _ in range(15):
                        time.sleep(0.25)
                        live_eggs_init = read_live_eggs()
                        if live_eggs_init.get("worldId") == r_cfg["world_id"]:
                            break
                allowed_cats = resolve_egg_cats(args.egg_tiers)
                t_now_pos = read_telem()
                cpos = (t_now_pos["x"], t_now_pos["y"], t_now_pos["z"]) if t_now_pos else None
                plan, emeta = build_egg_plan(
                    live_eggs_init,
                    region_tps,
                    allowed_cats,
                    cur_pos=cpos,
                    sample_n=args.sample_per_region,
                )
                log(f"[EGG PLAN] {r_cfg['name']} 雷达共 {emeta['total_live']} 颗蛋 -> 筛选({args.egg_tiers})后 {emeta['kept_tp']} 个传送 + {emeta['kept_egg']} 颗蛋")
            elif r_cfg["plan"]:
                if args.sample_per_region > 0:
                    import random as _rnd
                    full_steps, _ = load_plan_steps(r_cfg["plan"], exclude_ids=r_cfg["exclude_ids"], radar_only=False)
                    # Pair each FLY with its preceding TP
                    pairs = []
                    cur_tp = None
                    for st in full_steps:
                        if st[0] == "TP":
                            cur_tp = st
                        else:
                            pairs.append((cur_tp, st))
                    picked = _rnd.sample(pairs, min(args.sample_per_region, len(pairs)))
                    plan = []
                    for tp_st, fly_st in picked:
                        if tp_st is not None:
                            plan.append(tp_st)
                        plan.append(fly_st)
                    log(f"[SAMPLE TEST] {r_cfg['name']} 随机抽样 {len(picked)} 个点: {[p[1][1] for p in picked]}")
                else:
                    live_init = read_live_chests()
                    if args.radar_only and r_cfg["world_id"] and live_init.get("worldId") != r_cfg["world_id"]:
                        for _ in range(15):
                            time.sleep(0.25)
                            live_init = read_live_chests()
                            if live_init.get("worldId") == r_cfg["world_id"]:
                                break
                    use_radar = bool(args.radar_only and live_init.get("items"))
                    if args.radar_only and not use_radar:
                        log(f"[RADAR FILTER] {r_cfg['name']} 未检测到今日刷新宝箱，跳过该区域。")
                        plan = []
                    else:
                        plan, pmeta = load_plan_steps(
                            r_cfg["plan"],
                            exclude_ids=r_cfg["exclude_ids"],
                            radar_only=use_radar,
                            live_data=live_init,
                            include_mimic_in_radar=(not args.open_chests),
                        )
                        stats["skipped_mimic"] += pmeta.get("skipped_mimic", 0)
                        if use_radar:
                            log(f"[RADAR FILTER] {r_cfg['name']} 已精简路线: {pmeta.get('kept_tp',0)} 个传送点 + {pmeta.get('kept_fly',0)} 个真宝箱 (已自动跳过 {pmeta.get('skipped_mimic',0)} 个宝箱怪)")
                        else:
                            log(f"[PLAN] {r_cfg['name']} 全点位路线加载完成: 共 {len(plan)} 步 ({pmeta.get('kept_fly',0)} 个飞行点)")
            else:
                plan = []


            total_fly_in_reg = sum(1 for s in plan if s[0] in ("FLY", "EGG"))
            done_fly_in_reg = 0
            skip_until_next_tp = False

            for idx, (kind, label, xyz, cy, icon_xyz) in enumerate(plan, 1):
                if is_stop_pressed():
                    stats["stopped_by_hotkey"] = True
                    log(f"Stopped by {stop_key_name}")
                    break
                if kind == "TP":
                    skip_until_next_tp = False
                    if hud:
                        hud.update(f"{r_cfg['name']} ({done_fly_in_reg}/{total_fly_in_reg}) 传送:{label} | " + (f"已捡蛋:{stats['eggs_picked']}" if args.eggs else f"已开:{stats['opened_real']}"))
                    t0 = time.time()
                    try:
                        ok = ctrl.teleport_to(label, xyz, icon_xyz=icon_xyz)
                    except Exception as e:
                        log(f"[ERR] TP step {idx} ({label}) exception: {e}\n{traceback.format_exc()}")
                        try:
                            ctrl.release_all()
                        except Exception:
                            pass
                        ok = False
                    if ok: stats["tp_ok"] += 1
                    else: stats["tp_fail"] += 1
                    record_out({"region": r_cfg["name"], "step": idx, "kind": "TP", "label": label, "ok": ok, "elapsed": round(time.time() - t0, 2)})
                    if not ok:
                        log(f"[WARN] TP to {label} failed, skipping cluster until next TP.")
                        skip_until_next_tp = True
                else:
                    done_fly_in_reg += 1
                    if skip_until_next_tp:
                        stats["fly_fail"] += 1
                        record_out({"region": r_cfg["name"], "step": idx, "kind": "FLY", "label": label, "ok": False, "reason": "TP_FAILED"})
                        continue
                    if kind == "EGG" and match_live_egg(xyz, read_live_eggs(), max_dist=6.0, live_id=icon_xyz) is None:
                        log(f">>> [{r_cfg['name']} {idx}/{len(plan)}] {label} 已不在雷达列表中（可能同窝顺手已捡），直接跳过")
                        stats["eggs_picked"] += 1
                        record_out({"region": r_cfg["name"], "step": idx, "kind": "EGG", "label": label, "ok": True, "picked": True, "already_gone": True})
                        continue
                    if not calibrated:
                        ctrl.calibrate_mouse()
                        calibrated = True
                    t_cur = read_telem()
                    est_d = math.dist((t_cur["x"], t_cur["y"], t_cur["z"]), xyz) if t_cur else 100.0
                    # Smart Long-Distance TP: if direct flight > 230m and nearest TP saves >= 90m, teleport first!
                    if region_tps and t_cur and t_cur.get("worldId") not in (200,) and est_d > 230.0:
                        best_tp = min(region_tps, key=lambda tp: math.dist(tp[1], xyz))
                        d_from_tp = math.dist(best_tp[1], xyz)
                        if d_from_tp + 90.0 < est_d:
                            log(f"[SMART TP] 目标 {label} 直飞需 {est_d:.0f}m -> 先传至最近传送点【{best_tp[0]}】(传后仅 {d_from_tp:.0f}m)")
                            if hud:
                                hud.update(f"{r_cfg['name']} ({done_fly_in_reg}/{total_fly_in_reg}) 就近传送:{best_tp[0]} | " + (f"已捡蛋:{stats['eggs_picked']}" if args.eggs else f"已开:{stats['opened_real']}"))
                            tp_ok = ctrl.teleport_to(best_tp[0], best_tp[1], icon_xyz=best_tp[2])
                            if tp_ok:
                                stats["tp_ok"] += 1
                                t_cur = read_telem()
                                est_d = math.dist((t_cur["x"], t_cur["y"], t_cur["z"]), xyz) if t_cur else d_from_tp
                            else:
                                stats["tp_fail"] += 1
                    if hud:
                        hud.update(f"{r_cfg['name']} ({done_fly_in_reg}/{total_fly_in_reg}) {label} | " + (f"已捡蛋:{stats['eggs_picked']}" if args.eggs else f"已开:{stats['opened_real']}"))
                    to_sec = max(45.0, min(95.0, est_d / 4.2 + 25.0))
                    # For EGG mode: if already on foot and next egg is close (<25m) with small dy (<4m), walk directly!
                    use_ground_chain = False
                    if kind == "EGG" and t_cur and (not t_cur.get("mounted")) and est_d <= 25.0 and abs(xyz[1] - t_cur["y"]) <= 4.0:
                        use_ground_chain = True
                    if use_ground_chain:
                        log(f">>> [{r_cfg['name']} {idx}/{len(plan)}] Walking to nearby egg {label} {xyz} (est={est_d:.1f}m) ...")
                        try:
                            res = ctrl.walk_to(label, xyz, timeout_sec=35.0)
                        except Exception as e:
                            log(f"[ERR] walk_to step {idx} ({label}) exception: {e}\n{traceback.format_exc()}")
                            try:
                                ctrl.release_all()
                            except Exception:
                                pass
                            res = {"ok": False, "reason": f"EXCEPTION:{type(e).__name__}", "label": label}
                    else:
                        log(f">>> [{r_cfg['name']} {idx}/{len(plan)}] Flying to {label} {xyz} (est={est_d:.0f}m, to={to_sec:.0f}s) ...")
                        try:
                            res = ctrl.fly_to(label, xyz, cruise_y=cy, timeout_sec=to_sec)
                        except Exception as e:
                            log(f"[ERR] fly_to step {idx} ({label}) exception: {e}\n{traceback.format_exc()}")
                            try:
                                ctrl.release_all()
                            except Exception:
                                pass
                            res = {"ok": False, "reason": f"EXCEPTION:{type(e).__name__}", "label": label}
                    res["region"] = r_cfg["name"]
                    res["step"] = idx
                    res["kind"] = kind
                    if res.get("ok"):
                        stats["fly_ok"] += 1
                        if kind == "EGG":
                            einfo = ctrl.pickup_egg(label, xyz, live_id=icon_xyz, max_attempts=3)
                            res.update(einfo)
                            if einfo.get("picked"):
                                stats["eggs_picked"] += 1
                            else:
                                stats["eggs_skipped"] += 1
                        elif args.open_chests or args.verify_interact:
                            live_data = read_live_chests()
                            hit = match_live_chest(xyz, live_data, max_dist=8.5)
                            if hit:
                                is_mimic = (hit.get("cat") == "chest_mimic")
                                res["live_id"] = hit.get("id")
                                if args.open_chests and is_mimic:
                                    stats["skipped_mimic"] += 1
                                    res.update({"spawned": True, "is_mimic": True, "opened": False, "action": "SKIP_MIMIC"})
                                    log(f"  [MIMIC SKIP] {label} 检测到宝箱怪 (id={hit.get('id')})，严格跳过不交互")
                                else:
                                    vinfo = ctrl.verify_chest_interact(
                                        label,
                                        (hit["x"], hit["y"], hit["z"]),
                                        is_mimic=is_mimic,
                                        allow_open=(args.open_chests and not is_mimic),
                                        live_id=hit.get("id"),
                                    )
                                    res.update(vinfo)
                                    if args.open_chests and not is_mimic:
                                        if vinfo.get("opened"):
                                            stats["opened_real"] += 1
                                        else:
                                            stats["open_fail"] += 1
                            else:
                                stats["unspawned"] += 1
                                res["spawned"] = False
                                res["interact_ok"] = None
                                res["opened"] = False
                    else:
                        stats["fly_fail"] += 1
                    record_out(res)
                    log(f"<<< RESULT: {res}")
                    if not res.get("ok") and res.get("reason") == "F8_STOP":
                        stats["stopped_by_hotkey"] = True
                        break
                    time.sleep(0.35)
    except Exception as e:
        log(f"[FATAL] Unhandled exception in main loop: {e}\n{traceback.format_exc()}")
        try:
            ctrl.release_all()
        except Exception:
            pass
    finally:
        if hud:
            hud.close()
        if os.path.exists(ACTIVE_FLAG):
            try:
                os.remove(ACTIVE_FLAG)
            except Exception:
                pass
        total_sec = round(time.time() - run_t0, 1)
        log(f"=== RUN SUMMARY | 区域={stats['region']} | 模式={stats['mode']} | 耗时={total_sec}s ({total_sec/60:.1f}m) | 传送={stats['tp_ok']}/{stats['tp_ok']+stats['tp_fail']} | 抵达={stats['fly_ok']}/{stats['fly_ok']+stats['fly_fail']} | 已开真宝箱={stats['opened_real']} | 开箱失败={stats['open_fail']} | 已捡蛋={stats['eggs_picked']} | 跳过蛋={stats['eggs_skipped']} | 跳过宝箱怪={stats['skipped_mimic']} | 无箱点位={stats['unspawned']} | 急停({stop_key_name})={stats['stopped_by_hotkey']} ===")
        log(f"=== 日志已保存: {run_log} ===")
        log("=== ChestRunner v1.2.1 Exit ===")
        if interactive_mode:
            minimize_own_console(restore=True)
            try:
                input("\n运行结束，按回车键退出...")
            except EOFError:
                pass
