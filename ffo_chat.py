# -*- coding: utf-8 -*-
"""
ffo_chat.py — QQ幻想 聊天监控推送工具（最终成品版）
=====================================================================
界面：绑定窗口 / 频道勾选 / 间隔 / 模式 / 关键词 / Bark 设置
坐标全部内置（不再需要采集）：
  打开大聊天窗口 (14,596)
  频道按钮：系统(268,198) 战场(317,196) 军团(368,195) 战队(420,201)
           队伍(470,200) 师徒(522,199) 家族(572,198) 密语(624,198)
           附近(672,199) 世界(723,199)
  关闭大聊天窗口 (777,170)
  聊天内容区域 (240,315)-(740,650)（标签行 y<305 排除，消息区 315-650 全收）

每轮工作流程：打开聊天窗 → 逐个点开勾选频道 → 识别 → 按模式处理
→ 全部处理完点关闭 → 等间隔 → 下轮

模式1 新消息推送：首轮记基线，之后每轮只推新出现的聊天行
模式2 关键词推送：识别后逐行匹配关键词，命中即推（去重不重推）

用法：py -3 ffo_chat.py（自动请求管理员）
打包：py -3 -m PyInstaller --onefile --windowed --collect-all rapidocr_onnxruntime --collect-all onnxruntime ffo_chat.py
"""
import ctypes
import ctypes.wintypes as wt
import difflib
import io
import json
import os
import re
import sys
import time
import traceback
import threading
import urllib.parse
import urllib.request

import win32con
import win32gui

import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.windll.kernel32

# 日志/配置都放 exe 旁边（__file__ 在 onefile 里指向临时解压目录，不能用）
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(sys.executable)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(APP_DIR, "ffo_chat.log")
CONFIG_PATH = os.path.join(APP_DIR, "ffo_chat_config.json")


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------- 提权
def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin():
    params = " ".join(f'"{a}"' for a in sys.argv[1:])
    ret = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, f'"{__file__}" {params}', None, 1)
    log(f"提权请求已发出（ret={ret}），请在 UAC 弹窗点「是」")
    sys.exit(0)


# ---------------------------------------------------------------- 前台
def force_foreground(hwnd):
    fg = user32.GetForegroundWindow()
    if fg == hwnd:
        return True
    fg_tid = user32.GetWindowThreadProcessId(fg, None)
    cur_tid = kernel32.GetCurrentThreadId()
    attached = False
    if fg_tid and fg_tid != cur_tid:
        attached = user32.AttachThreadInput(cur_tid, fg_tid, True)
    try:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        time.sleep(0.15)
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)
        time.sleep(0.25)
    finally:
        if attached:
            user32.AttachThreadInput(cur_tid, fg_tid, False)
    return user32.GetForegroundWindow() == hwnd


# ---------------------------------------------------------------- SendInput
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("mi", MOUSEINPUT)]


def screen_to_abs(sx, sy):
    vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    vh = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    nx = int(round((sx - vx) * 65535.0 / max(1, vw - 1)))
    ny = int(round((sy - vy) * 65535.0 / max(1, vh - 1)))
    return nx, ny


def sendinput_click(sx, sy):
    nx, ny = screen_to_abs(sx, sy)
    user32.SetCursorPos(int(sx), int(sy))
    time.sleep(0.02)
    seq = [(0x8001, nx, ny),
           (0x8001 | 0x0002, nx, ny),
           (0x8001 | 0x0004, nx, ny)]
    inputs = []
    for flag, dx, dy in seq:
        inp = INPUT()
        inp.type = 0
        inp.mi.dx = dx
        inp.mi.dy = dy
        inp.mi.dwFlags = flag
        inputs.append(inp)
    arr = (INPUT * len(inputs))(*inputs)
    return user32.SendInput(len(inputs), ctypes.byref(arr), ctypes.sizeof(INPUT))


# ---------------------------------------------------------------- 抓图
class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD),
                ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


def grab_printwindow(hwnd, target_w=1030):
    l, t, r, b = win32gui.GetWindowRect(hwnd)
    w, h = r - l, b - t
    if w <= 0 or h <= 0:
        return None
    hdc = user32.GetWindowDC(hwnd)
    if not hdc:
        return None
    mdc = ctypes.windll.gdi32.CreateCompatibleDC(hdc)
    bmp = ctypes.windll.gdi32.CreateCompatibleBitmap(hdc, w, h)
    ctypes.windll.gdi32.SelectObject(mdc, bmp)
    ok = user32.PrintWindow(hwnd, mdc, 0x00000002)
    if not ok:
        ctypes.windll.gdi32.BitBlt(mdc, 0, 0, w, h, hdc, 0, 0,
                                   win32con.SRCCOPY | 0x40000000)
    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth = w
    bi.biHeight = -h
    bi.biPlanes = 1
    bi.biBitCount = 32
    bi.biCompression = 0
    buf = ctypes.create_string_buffer(w * h * 4)
    got = ctypes.windll.gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    ctypes.windll.gdi32.DeleteObject(bmp)
    ctypes.windll.gdi32.DeleteDC(mdc)
    user32.ReleaseDC(hwnd, hdc)
    if not got:
        return None
    data = buf.raw
    step = max(1, -(-w // max(1, target_w)))
    sw, sh = w // step, h // step
    out = bytearray(sw * sh * 3)
    stride = w * 4
    o = 0
    for y in range(0, h, step):
        if o + sw * 3 > len(out):
            break
        row = data[y * stride:(y + 1) * stride]
        rc, gc, bc = row[2::4 * step], row[1::4 * step], row[0::4 * step]
        n = min(sw, len(rc), len(gc), len(bc))
        if n <= 0:
            break
        out[o:o + n * 3:3] = rc[:n]
        out[o + 1:o + n * 3:3] = gc[:n]
        out[o + 2:o + n * 3:3] = bc[:n]
        o += sw * 3
    return sw, o // (sw * 3), bytes(out[:o])


# ---------------------------------------------------------------- 窗口枚举
def find_game_windows():
    wins = []

    def cb(h, _):
        try:
            if not win32gui.IsWindowVisible(h):
                return True
            cls = win32gui.GetClassName(h)
            title = win32gui.GetWindowText(h)
            is_game = (cls == "QQSwordWinClass"
                       or title.startswith("QQ自由幻想") or title.startswith("QQ幻想Online"))
            if is_game:
                l, t, r_, b_ = win32gui.GetWindowRect(h)
                wins.append((h, title, (r_ - l, b_ - t),
                             (l, t, r_, b_),
                             bool(win32gui.IsIconic(h))))
        except Exception:
            pass
        return True

    user32.EnumWindows(
        ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_long)(cb), 0)
    wins.sort(key=lambda w: -(w[2][0] * w[2][1]))
    return wins


# ---------------------------------------------------------------- 内置坐标
OPEN_BTN = (14, 596)                 # 打开大聊天窗口
CLOSE_BTN = (777, 170)               # 关闭大聊天窗口
CLOSE_BTN_REGION = (771, 165, 786, 183)  # 关闭按钮区域（聊天窗打开时=暗色面板，均值亮度≈52；关闭时透出场景≈151）
CHAT_REGION_OPEN_MAX_BRIGHT = 100    # 均值亮度阈值：<100 判定聊天窗已打开
CHAT_REGION = (240, 315, 740, 650)   # OCR 识别范围 = 消息显示区（绿块），只扫这块
# 系统信息框行文本过滤（安全网）：系统框内容会渗过 x240 边界进 OCR 结果，
# 按文本特征整行丢弃。OCR 常把「系统」误读成 索统/尤统/糸统，几种都收
SYSTEM_LINE_RE = re.compile(r"^[【\[]?[系统尤糸索]统[】\]]?")
CHANNELS = {
    "系统": (268, 198),
    "战场": (317, 196),
    "军团": (368, 195),
    "战队": (420, 201),
    "队伍": (470, 200),
    "师徒": (522, 199),
    "家族": (572, 198),
    "密语": (624, 198),
    "附近": (672, 199),
    "世界": (723, 199),
}
CHANNEL_ORDER = ["系统", "战场", "军团", "战队", "队伍", "师徒", "家族", "密语", "附近", "世界"]

# 频道标记列左缘阈值：实测标记框左缘 <=292、内容行左缘 >=316，取 300 居中。
# 框左缘 <300 的行视为「标记行」或「OCR 把多行合并成的框」，内容行不会落进来
MARKER_COL_X = 300
_NONWORD_RE = re.compile(r"^[^\u4e00-\u9fa5a-zA-Z0-9]*")


def _fuzzy_name_at(row, name, max_scan=1):
    """行首模糊匹配频道名（OCR 把标记读歪：泄界人=【世界】、糸统=【系统】…）。
    只在行首 0 字内找——频道名在行中间出现的是物品名/玩家名，不是标记
    （「出售家族徽章」会在第 1 位误命中，剥掉「家族」把消息切坏）。
    返回命中区间 (start, end)，无则 None。"""
    n = len(name)
    best = None
    for i in range(0, min(len(row) - n + 1, max_scan)):
        for L in (n, n + 1):        # 允许标记多读/少读一个字
            if i + L > len(row):
                continue
            r = difflib.SequenceMatcher(None, row[i:i + L], name).ratio()
            if r >= 0.7:
                if best is None or r > best[0]:
                    best = (r, i, i + L)
        if n == 2 and sum(a == b for a, b in zip(row[i:i + 2], name)) >= 1:
            if best is None:
                best = (0.71, i, i + 2)   # 两字频道名单字读歪（糸统/索统/尤统）
    return (best[1], best[2]) if best else None


def _marker_span(text):
    """频道标记判定（L1-L4）：返回 (start, end)。
    end==0：精确标记，整行（含标记）作消息头；
    (s,e) s/e>0：模糊标记（OCR 读歪），返回剥掉读歪部分的区间。非标记 None。"""
    for name in CHANNEL_ORDER:
        if text.startswith("【" + name + "】") or text.startswith("[" + name + "]"):
            return (0, 0)
    if text[:1] in ("【", "["):
        for name in CHANNEL_ORDER:
            if text[1:].startswith(name):
                return (0, 0)
    m = _NONWORD_RE.match(text)
    if m:
        for name in CHANNEL_ORDER:
            if text[m.end():].startswith(name):
                return (0, 0)
    # L4 模糊：行首符号剥掉后模糊匹配频道名
    base = m.end() if m else 0
    for name in CHANNEL_ORDER:
        sp = _fuzzy_name_at(text[base:], name)
        if sp:
            return (base + sp[0], base + sp[1])
    return None


def _repeat_split(text):
    """连发同玩家的重复前缀切分：「家族小艺小艺：6家族小艺小艺：打」切成两条。
    前缀 2-12 字，中间允许夹内容（0-12 字），再跟前缀——覆盖「前缀+内容」连发。
    正常消息不会误切（前缀不会隔内容重复出现）。"""
    m = re.match(r"^(.{2,12}?)(.{0,12}?)\1", text)
    if m and m.end() < len(text):
        pos = len(m.group(1)) + len(m.group(2))
        return [text[:pos].strip(), text[pos:].strip()]
    return None


def _mid_struct_marker(text):
    """行中出现的频道名做「结构判定」：像「频道名+玩家昵称+:+内容」的才切。
    判定：名后有 】]/）/工，或名后 8 字内出现 :/：（玩家昵称一般 2-6 字）。
    误伤风险：「出售【家族】徽章」这类物品名含频道名且带括号——罕见，接受。"""
    for name in CHANNEL_ORDER:
        p = text.find(name)
        while p >= 1:
            after = text[p + len(name):p + len(name) + 9]
            if after[:1] in "】]）】工" or ":" in after or "：" in after:
                return p
            p = text.find(name, p + 1)
    return -1


def _split_merged_row(text):
    """OCR 把多行合并成一个框（框左缘在标记列）且行首没识别出标记时的行内切分。
    ① 频道名（位置 1-20）后跟括号类字符（家族工/世界】）→ 切；② 连发重复前缀 → 切。
    返回片段列表，无法切分返回 None。"""
    for name in CHANNEL_ORDER:
        p = text.find(name, 1, 20)
        if p >= 1 and text[p + len(name):p + len(name) + 1] in "】〉》」】]工╮":
            return [text[:p].strip(), text[p:].strip()]
    return _repeat_split(text)

# 正则示例库（关键词框旁「正则示例」按钮弹出，点「填入」追加到关键词框）
# 每项：(中文说明, 正则写法)
REGEX_GROUPS = [
    ("物品类", [
        ("龙开头、任意字、卡结尾（龙翼越宝卡、龙魂卡…）", "/龙.*卡/"),
        ("含龙翼、龙魂、龙之 任一", "/龙翼|龙魂|龙之/"),
        ("仙器开头、出售结尾", "/仙器.*出售/"),
        ("数字+套（3套、10套…）", "/\\d+套/"),
    ]),
    ("频道类", [
        ("只看世界频道发的", "/^【世界】/"),
        ("家族频道且含招人", "/【家族】.*招人/"),
    ]),
    ("组合技巧", [
        ("含出售、求购 任一", "/出售|求购/"),
        ("世界频道且含水果", "/^【世界】.*水果/"),
    ]),
]

# 频道标记白名单：只有「【频道名】/[频道名]」精确匹配才算新消息起点，
# 交易消息里的物品方括号（[主幻智慧卡+5]、[精炼粉]）不算频道标记。
# 三层鲁棒判定，防 OCR 变形（丢括号/括号变形）：
#   1. 精确：【家族】/[家族]
#   2. 前缀【或[ + 频道名开头（容忍后括号丢失，如「【家族阿拉丁神登:」）
#   3. 行首任意符号剥掉 + 频道名开头（容忍【被识别成〈/（等）
def _strip_channel_prefix(text):
    """推送正文去掉频道标记前缀——Bark 标题已带频道（QQ幻想/世界），正文只留
    「玩家昵称:内容」。只剥带括号的标记（【世界】/[家族]/（家族）…）；
    无括号/模糊读歪的标记（泄界人/家族工）剥不干净，保留原文。"""
    for name in CHANNEL_ORDER:
        for p in ("【" + name + "】", "[" + name + "]"):
            if text.startswith(p):
                return text[len(p):].strip()
    m = _NONWORD_RE.match(text)
    if m and m.end() > 0:      # 有实际符号前缀（（家族）/〈世界〉…）才剥
        rest = text[m.end():]
        for name in CHANNEL_ORDER:
            if rest.startswith(name):
                return rest[len(name):].lstrip("】〉》」】])）").strip()
    return text


def _is_channel_marker(row):
    """兼容包装：test_marker.py 用；语义= _marker_span 命中任意一层"""
    return _marker_span(row) is not None


def _merge_messages(raw_lines):
    """OCR 视觉行 → 完整消息。
    raw_lines: [(y, x, text)]，x 是行框左缘（区分标记列/内容列）。
    规则：
      1. 同一视觉行（y 差 <= 8）按 x 拼接
      2. 频道标记（L1 精确 / L2 前缀 / L3 剥符号 / L4 模糊容错读歪）= 新消息起点
      3. 起点之后到下一个起点之间的行全部并入（跨行消息）
      4. 框左缘 <MARKER_COL_X 但没识别出标记的行 = OCR 把多行合并成一个框，
         走 _split_merged_row 行内切分（频道名+括号字符 / 连发重复前缀）
      5. 最后一条没有频道名后缀也算完整一条
    """
    items = sorted(raw_lines, key=lambda l: (round(l[0]), l[1]))
    vis = []
    for y, x, text in items:
        if vis and abs(y - vis[-1][0]) <= 8:
            vis[-1][1].append((x, text))
        else:
            vis.append([y, [(x, text)]])
    rows = []
    for y, chunks in vis:
        chunks.sort()
        rows.append((chunks[0][0], "".join(t for _, t in chunks)))

    msgs, cur = [], ""
    for x, text in rows:
        span = _marker_span(text)
        if span is not None:
            if cur.strip():
                msgs.append(cur.strip())
            if span == (0, 0):
                body = text                    # 精确标记：整行（含标记）作消息头
            else:
                body = text[span[1]:].lstrip("，。、；：！？…─-—~·「」『』〈〉《》")  # 模糊标记：剥掉读歪部分
            if x < MARKER_COL_X:
                # 标记列里的一行若含连发重复前缀（同玩家连发多条被 OCR 并成一行），继续切
                segs = _repeat_split(body)
                if segs:
                    msgs.extend(s for s in segs[:-1])
                    cur = segs[-1]
                else:
                    cur = body
            else:
                cur = body
        elif x < MARKER_COL_X:
            # 框左缘在标记列却没识别出行首标记 → OCR 合并框，行内切分
            # ① 结构判定：行中频道名后带括号或名后 8 字内有冒号 → 频道名+昵称+:+内容
            p = _mid_struct_marker(text)
            if p >= 1:
                if cur.strip():
                    msgs.append((cur + text[:p]).strip())
                else:
                    msgs.append(text[:p].strip())
                cur = text[p:].strip()
            else:
                segs = _split_merged_row(text)
                if segs:
                    if cur.strip():
                        # 首片段是上一条消息的尾巴，并进去；其余各成一条
                        msgs.append((cur + segs[0]).strip())
                        msgs.extend(segs[1:-1])
                    else:
                        msgs.extend(segs[:-1])
                    cur = segs[-1]
                else:
                    cur += text
        else:
            cur += text
    if cur.strip():
        msgs.append(cur.strip())
    return msgs


def chat_window_open(hwnd):
    """抓关闭按钮区域，均值亮度 < 阈值 → 聊天窗已打开（暗色按钮面板 vs 亮色游戏场景）"""
    g = grab_printwindow(hwnd, 1030)
    if not g:
        return False
    sw, sh, rgb = g
    x0, y0, x1, y1 = CLOSE_BTN_REGION
    y0, y1 = max(0, y0), min(sh, y1)
    x0, x1 = max(0, x0), min(sw, x1)
    if y1 <= y0 or x1 <= x0:
        return False
    total = 0
    n = 0
    for y in range(y0, y1):
        base = y * sw * 3
        for x in range(x0, x1):
            i = base + x * 3
            total += rgb[i] + rgb[i + 1] + rgb[i + 2]
            n += 1
    if not n:
        return False
    return (total / (n * 3)) < CHAT_REGION_OPEN_MAX_BRIGHT


def _frame_sig(hwnd):
    """抓聊天区内容的哈希指纹（用于频道点击前后对比，验证切换是否生效）"""
    g = grab_printwindow(hwnd, 1030)
    if not g:
        return None
    sw, sh, rgb = g
    x0, y0, x1, y1 = CHAT_REGION
    y0, y1 = max(0, y0), min(sh, y1)
    x0, x1 = max(0, x0), min(sw, x1)
    if y1 <= y0 or x1 <= x0:
        return None
    import hashlib
    h = hashlib.md5()
    step = 4  # 采样步长，够敏感又省时间
    for y in range(y0, y1, step):
        base = y * sw * 3
        h.update(rgb[base:base + sw * 3:step * 3])
    return h.hexdigest()


# ---------------------------------------------------------------- Bark 推送
def play_alert():
    """本机声音提示：模式2 命中关键词时循环响约 10 秒（两声一组：880Hz→1175Hz，
    每组 600ms × 16 组 ≈ 9.6s），后台线程调用不阻塞监控。"""
    try:
        import winsound
        for _ in range(16):
            winsound.Beep(880, 300)
            winsound.Beep(1175, 300)
    except Exception:
        pass


def bark_push(server, key, title, body):
    try:
        if not server:
            server = "https://api.day.app"
        server = server.rstrip("/")
        t = urllib.parse.quote(title)
        b = urllib.parse.quote(body)
        url = f"{server}/{key}/{t}/{b}"
        req = urllib.request.Request(url, headers={"User-Agent": "ffo-chat/1.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            code = resp.status
            text = resp.read().decode("utf-8", "ignore")
        ok = (code == 200) and ("success" in text.lower() or text.strip() == "")
        return ok, f"HTTP {code} {text[:50]}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"


def push_with_retry(pusher, server, key, title, body, attempts=3, delays=(5, 15), log_cb=None):
    """带重试的推送：失败按 delays 退避重试 attempts 次，全失败返回 (False, 最后错误)。
    log_cb：每轮尝试都回调留痕（用户要求看得见重试过程）。"""
    last = "no attempt"
    for i in range(attempts):
        ok, detail = pusher(server, key, title, body)
        if ok:
            if log_cb:
                log_cb(f"  [PUSH OK 第 {i + 1} 次尝试] {title}")
                for bl in body.splitlines()[:40]:
                    log_cb(f"    {bl}")
            return True, f"第 {i + 1} 次成功（{detail}）"
        last = detail
        if log_cb:
            more = "重试中…" if i < attempts - 1 else "留队列待补发"
            log_cb(f"  [PUSH FAIL 第 {i + 1}/{attempts} 次] {title} ({detail})，{more}")
        if i < attempts - 1:
            time.sleep(delays[min(i, len(delays) - 1)])
    return False, last


def _kw_matches(s, kws, pats):
    """关键词命中判定：pats 与 kws 一一对应（None=字面匹配），任一命中即 True。
    字面匹配忽略大小写（英文关键词 Dragon 可命中 dragon）；正则在解析时已带 IGNORECASE"""
    sl = s.lower()
    return any((p.search(s) if p is not None else k.lower() in sl)
               for p, k in zip(pats, kws))


def _norm_line(s):
    """OCR 行归一化：去空白、统一括号全半角——降低 OCR 波动导致的假新消息"""
    s = re.sub(r"\s+", "", s)
    for a, b in (("［", "["), ("］", "]"), ("【", "["), ("】", "]"),
                 ("（", "("), ("）", ")"), ("～", "~")):
        s = s.replace(a, b)
    return s


def _is_new(cur_norm, prev_norms):
    """模糊判定：cur 与 prev 里任一行视为同一消息则不是新消息
    - 相似度 >= 0.75（OCR 细节波动）
    - 子串包含（OCR 漏读部分行，如玩家名行时有时无）"""
    for p in prev_norms:
        if difflib.SequenceMatcher(None, cur_norm, p).ratio() >= 0.75:
            return False
        if cur_norm and p and (cur_norm in p or p in cur_norm):
            return False
    return True


# ---------------------------------------------------------------- GUI
class App:
    def __init__(self, root):
        self.root = root
        root.title("QQ幻想 聊天监控推送")
        root.geometry("760x720")

        self.hwnd = None
        self.busy = False
        self.running = False
        self._first_cycle = True
        self._prev_lines = {}     # 模式1：频道 -> 已见集合
        self._seen_lines = {}     # 模式2：频道 -> 已处理集合
        self._push_queue = []     # 监控停止时未送达的推送（补发队列）
        self._push_lock = threading.Lock()
        self._pusher_worker = None
        self._ocr_engine = None
        self._thumbs = []

        self._build()
        self.load_config()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------------- UI ----------------
    def _build(self):
        # 绑定
        top = ttk.Frame(self.root)
        top.pack(fill=tk.X, padx=8, pady=8)
        ttk.Button(top, text="绑定游戏窗口", command=self.bind_window).pack(side=tk.LEFT, padx=4)
        self.status = ttk.Label(top, text="未绑定窗口", foreground="#9ACD32")
        self.status.pack(side=tk.LEFT, padx=12)

        # 频道勾选
        ch_frame = ttk.LabelFrame(self.root, text="监控频道（勾选要监控的，可多选）")
        ch_frame.pack(fill=tk.X, padx=8, pady=4)
        self.channel_vars = {}
        for ch in CHANNEL_ORDER:
            var = tk.BooleanVar(value=False)   # 全新状态默认全不勾
            self.channel_vars[ch] = var
            ttk.Checkbutton(ch_frame, text=ch, variable=var).pack(
                side=tk.LEFT, padx=10)

        # 运行配置
        cfg = ttk.LabelFrame(self.root, text="运行配置")
        cfg.pack(fill=tk.X, padx=8, pady=4)

        r1 = ttk.Frame(cfg)
        r1.pack(fill=tk.X, padx=8, pady=4)
        ttk.Label(r1, text="轮询间隔(秒):").pack(side=tk.LEFT, padx=(0, 4))
        self.interval_var = tk.StringVar(value="30")
        ttk.Entry(r1, textvariable=self.interval_var, width=6,
                  font=("Consolas", 10)).pack(side=tk.LEFT, padx=4)
        ttk.Label(r1, text="工作模式:").pack(side=tk.LEFT, padx=(12, 4))
        self.mode_var = tk.StringVar(value="mode2")
        ttk.Radiobutton(r1, text="模式1 新消息推送", value="mode1",
                        variable=self.mode_var).pack(side=tk.LEFT, padx=4)
        ttk.Radiobutton(r1, text="模式2 关键词推送", value="mode2",
                        variable=self.mode_var).pack(side=tk.LEFT, padx=4)

        r2 = ttk.Frame(cfg)
        r2.pack(fill=tk.X, padx=8, pady=4)
        ttk.Label(r2, text="关键词(模式2):").pack(side=tk.LEFT, padx=(0, 4))
        self.kw_var = tk.StringVar(value="")
        ttk.Entry(r2, textvariable=self.kw_var, width=34,
                  font=("Consolas", 10)).pack(side=tk.LEFT, padx=4)
        ttk.Button(r2, text="正则示例", command=self._show_regex_help
                   ).pack(side=tk.LEFT, padx=6)
        self.sound_var = tk.BooleanVar(value=True)   # 模式2 命中时本机声音提示
        ttk.Checkbutton(r2, text="命中发声", variable=self.sound_var
                        ).pack(side=tk.LEFT, padx=10)
        r2h = ttk.Frame(cfg)
        r2h.pack(fill=tk.X, padx=8, pady=(0, 2))
        ttk.Label(r2h, text="逗号分隔（中英文逗号/顿号均可），命中任一即推送；"
                  "正则用 /…/ 包裹（如 /龙.*卡/），英文忽略大小写"
                  ).pack(side=tk.LEFT)

        r3 = ttk.Frame(cfg)
        r3.pack(fill=tk.X, padx=8, pady=4)
        ttk.Label(r3, text="Bark Key:").pack(side=tk.LEFT, padx=(0, 4))
        self.bark_key_var = tk.StringVar(value="")
        ttk.Entry(r3, textvariable=self.bark_key_var, width=28,
                  font=("Consolas", 10)).pack(side=tk.LEFT, padx=4)
        ttk.Label(r3, text="服务器:").pack(side=tk.LEFT, padx=(8, 4))
        self.bark_srv_var = tk.StringVar(value="https://api.day.app")
        ttk.Entry(r3, textvariable=self.bark_srv_var, width=24,
                  font=("Consolas", 10)).pack(side=tk.LEFT, padx=4)

        r4 = ttk.Frame(cfg)
        r4.pack(fill=tk.X, padx=8, pady=(4, 8))
        self.btn_run = tk.Button(r4, text="开始监控", command=self.toggle_run,
                                bg="#0A6E31", fg="#FFFFFF",
                                font=("Microsoft YaHei UI", 11, "bold"),
                                relief="flat", height=2)
        self.btn_run.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        ttk.Button(r4, text="清空输出", command=lambda: self.txt.delete("1.0", "end")
                   ).pack(side=tk.LEFT)

        # 输出
        out_box = ttk.LabelFrame(self.root, text="输出 / 推送记录")
        out_box.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        self.txt = tk.Text(out_box, bg="#111", fg="#8BE98B",
                           font=("Consolas", 10), insertbackground="#8BE98B", wrap="word")
        self.txt.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        # 频道着色：输出记录里 [家族]/[世界] 等频道名高亮成橙色，一眼可辨
        for ch in CHANNEL_ORDER:
            self.txt.tag_config(f"ch_{ch}", foreground="#FFA500")
        self._tag_re = re.compile(r"【?([" + re.escape("".join(CHANNEL_ORDER)) + r"])】?")

    # ---------------- 配置持久化 ----------------
    def load_config(self):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            return
        try:
            for ch in CHANNEL_ORDER:
                if ch in cfg.get("channels", {}):
                    self.channel_vars[ch].set(bool(cfg["channels"][ch]))
            self.interval_var.set(str(cfg.get("interval", 30)))
            self.mode_var.set(cfg.get("mode", "mode2"))
            self.kw_var.set(cfg.get("keywords", ""))
            self.bark_key_var.set(cfg.get("bark_key", ""))
            self.bark_srv_var.set(cfg.get("bark_server", "https://api.day.app"))
            self.sound_var.set(bool(cfg.get("sound", True)))
            # 不恢复上次绑定的窗口：游戏重启后旧 hwnd 已失效，显示「已绑定」但
            # 实际不可用会误导用户；每次启动都要求重新绑定（用户要求）
        except Exception:
            pass

    def save_config(self):
        cfg = {
            "channels": {c: self.channel_vars[c].get() for c in CHANNEL_ORDER},
            "interval": self.interval_var.get(),
            "mode": self.mode_var.get(),
            "keywords": self.kw_var.get(),
            "bark_key": self.bark_key_var.get(),
            "bark_server": self.bark_srv_var.get(),
            "sound": self.sound_var.get(),
        }
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _on_close(self):
        self.running = False
        self.save_config()
        # 关窗时快速补发一轮（每条单次尝试，不长时间卡界面；彻底失败则随进程结束）
        self._drain_push_queue(attempts=1, delays=())
        self.root.destroy()

    # ---------------- 绑定 ----------------
    def bind_window(self):
        wins = find_game_windows()
        if not wins:
            self.status.config(text="未找到游戏窗口，请先启动游戏")
            return
        dlg = tk.Toplevel(self.root)
        dlg.title("选择要监控的游戏窗口")
        dlg.geometry("760x440")
        dlg.transient(self.root)
        dlg.grab_set()
        ttk.Label(dlg, text=f"找到 {len(wins)} 个窗口，点击选中，双击直接绑定：",
                  font=("Microsoft YaHei", 10)).pack(pady=8, anchor=tk.W, padx=12)
        grid = ttk.Frame(dlg)
        grid.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)

        self._cards = []
        self._selected = None
        self._thumbs = []
        COLS = 3
        for idx, win_info in enumerate(wins):
            h, title, size, rect, mini = win_info
            row, col = divmod(idx, COLS)
            card = ttk.Frame(grid, relief="solid", borderwidth=2)
            card.grid(row=row, column=col, padx=8, pady=8, sticky="nsew")
            grid.columnconfigure(col, weight=1)
            try:
                # 只截角色名区域 (79,42)-(173,64)，放大显示，选窗口更直观
                g = grab_printwindow(h, 1030)
                if g:
                    sw, sh, rgb = g
                    x0, y0, x1, y1 = 79, 42, 173, 64
                    x0, y0 = max(0, x0), max(0, y0)
                    x1, y1 = min(sw, x1), min(sh, y1)
                    crop = bytearray()
                    for y in range(y0, y1):
                        crop.extend(rgb[y * sw * 3:(y + 1) * sw * 3])
                    img = Image.frombytes("RGB", (sw, y1 - y0), bytes(crop))
                    img = img.crop((x0, 0, x1, y1 - y0))
                    img = img.resize((220, max(1, int(220 * img.height / img.width))),
                                    Image.LANCZOS)
                    photo = ImageTk.PhotoImage(img)
                    self._thumbs.append(photo)
                    lbl = tk.Label(card, image=photo, bg="#111")
                    lbl.pack(padx=6, pady=(6, 2))
                    lbl.image = photo
            except Exception:
                pass
            info = tk.Label(card, text=f"hwnd={h}\n{size[0]}x{size[1]} ({rect[0]},{rect[1]})"
                                        + ("\n[最小化]" if mini else ""),
                            font=("Consolas", 9), justify=tk.LEFT, fg="#ddd")
            info.pack(padx=6, pady=(0, 6), anchor=tk.W)

            def make_pick(w, c):
                def pick(evt=None):
                    for f, _ in self._cards:
                        f.config(style="Card.TFrame")
                    c.config(style="CardSel.TFrame")
                    self._selected = w
                return pick

            def make_dbl(w):
                def dbl(evt=None):
                    dlg.destroy()
                    self.do_bind(w)
                return dbl

            card.bind("<Button-1>", make_pick(win_info, card))
            # 子控件（图片/文字）也要绑：Tk 事件不冒泡，点图片不会触发卡片的事件
            for child in card.winfo_children():
                child.bind("<Button-1>", make_pick(win_info, card))
                child.bind("<Double-Button-1>", make_dbl(win_info))
            self._cards.append((card, win_info))

        style = ttk.Style(dlg)
        style.configure("CardSel.TFrame", relief="solid", borderwidth=3,
                        background="#1a4d1a")
        style.configure("Card.TFrame", relief="solid", borderwidth=2,
                        background="#2b2b2b")
        btns = ttk.Frame(dlg)
        btns.pack(pady=8)
        ttk.Button(btns, text="绑定此窗口", command=self._bind_selected).pack(side=tk.LEFT, padx=8)
        ttk.Button(btns, text="取消", command=dlg.destroy).pack(side=tk.LEFT, padx=8)

    def _bind_selected(self):
        for w in self.root.winfo_children():
            if isinstance(w, tk.Toplevel):
                w.destroy()
                break
        if self._selected:
            self.do_bind(self._selected)
        else:
            self.status.config(text="未选择窗口")

    def do_bind(self, win_info):
        h, title, size, rect, mini = win_info
        if mini:
            win32gui.ShowWindow(h, win32con.SW_RESTORE)
            time.sleep(0.7)
        self.hwnd = h
        self.status.config(text=f"已绑定 hwnd={h} 窗口 {size[0]}x{size[1]}")

    # ---------------- 监控 ----------------
    def toggle_run(self):
        if self.running:
            self.running = False
            self.btn_run.config(text="开始监控", bg="#0A6E31")
            self.save_config()
            # 停止时后台补发未送达的推送（带重试），不卡界面
            threading.Thread(target=self._drain_push_queue, daemon=True).start()
            self._ui_log("监控已停止（配置已保存，未送达推送转入补发）")
            return
        checked = [c for c in CHANNEL_ORDER if self.channel_vars[c].get()]
        if not checked:
            self._ui_log("请至少勾选一个监控频道")
            return
        if not self.hwnd or not win32gui.IsWindow(self.hwnd):
            self._ui_log("请先绑定游戏窗口")
            return
        self._first_cycle = True
        self._prev_lines = {}
        self._seen_lines = {}
        self.running = True
        self.btn_run.config(text="停止监控", bg="#8B0000")
        mode_name = "模式1 新消息推送" if self.mode_var.get() == "mode1" else "模式2 关键词推送"
        self._ui_log(f"监控启动：频道={','.join(checked)} {mode_name} "
                     f"间隔={self.interval_var.get()}s")
        if self.mode_var.get() == "mode2":
            # 列出解析结果，确认关键词输入是否正确生效
            kws, pats = self._parse_keywords()
            if not kws:
                self._ui_log("注意：关键词为空，模式2 只记录不推送，请先输入关键词")
            else:
                desc = []
                for k, p in zip(kws, pats):
                    if p is not None:
                        desc.append(f"{k}（正则）")
                    elif k.startswith("/"):
                        desc.append(f"{k}（正则无效，按字面）")
                    else:
                        desc.append(f"{k}（字面）")
                self._ui_log("关键词识别：" + "；".join(desc))
        threading.Thread(target=self._monitor_loop, daemon=True).start()

    def _monitor_loop(self):
        while self.running:
            try:
                self._one_cycle()
                self.save_config()   # 每轮结束保存配置（关键词随时改也能落盘）
            except Exception:
                self._ui_log("异常: " + traceback.format_exc(limit=2).replace("\n", " | "))
            try:
                interval = max(3.0, float(self.interval_var.get()))
            except Exception:
                interval = 30.0
            slept = 0.0
            while slept < interval and self.running:
                time.sleep(0.5)
                slept += 0.5

    def _one_cycle(self):
        hwnd = self.hwnd
        if not win32gui.IsWindow(hwnd):
            self._ui_log("窗口丢失，监控停止")
            self.running = False
            return
        first = self._first_cycle
        self._first_cycle = False   # 只有真正首轮记基线，之后走新消息推送
        checked = [c for c in CHANNEL_ORDER if self.channel_vars[c].get()]
        if not checked:
            self._ui_log("没有勾选频道，跳过本轮")
            return

        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            time.sleep(0.7)
        ok = False
        for _ in range(3):
            ok = force_foreground(hwnd)
            if ok:
                break
            time.sleep(0.8)
        if not ok:
            self._ui_log("强抢前台失败，跳过本轮")
            return
        time.sleep(0.4)
        l, t, r_, b_ = win32gui.GetWindowRect(hwnd)

        # 1) 打开大聊天窗口（点完用关闭按钮区域特征验证，没开就重试）
        opened = False
        for attempt in range(3):
            sx, sy = l + OPEN_BTN[0], t + OPEN_BTN[1]
            sendinput_click(sx, sy)
            time.sleep(1.0)
            if chat_window_open(hwnd):
                opened = True
                break
            self._ui_log(f"聊天窗未打开（{attempt + 1}/3），重试…")
        if not opened:
            self._ui_log("聊天窗打开失败（3 次均失败），跳过本轮")
            return

        # 2) 逐个频道：点击 → 验证切换 → 识别 → 按模式处理
        for ch in checked:
            if not self.running:
                break
            cx, cy = CHANNELS[ch]
            sx, sy = l + cx, t + cy
            sig_before = _frame_sig(hwnd)
            clicked, lines = False, []
            for attempt in range(3):
                sendinput_click(sx, sy)
                time.sleep(1.2)
                sig_after = _frame_sig(hwnd)
                changed = sig_before is not None and sig_after is not None \
                    and sig_before != sig_after
                if not changed:
                    # 画面没变：可能点击失败，也可能本来就停在该频道——用内容判定
                    probe = self._ocr_chat(hwnd)
                    if any(m.startswith("【" + ch + "】") or m.startswith("[" + ch + "]")
                           for m in probe):
                        clicked, lines = True, probe
                        break
                if changed:
                    clicked = True
                    break
                self._ui_log(f"[{ch}] 频道切换疑似失败（{attempt + 1}/3），重试…")
                sig_before = sig_after
            if not clicked:
                self._ui_log(f"[{ch}] 切换失败 3 次，跳过该频道（内容可能是上一个频道的）")
                continue
            if not lines:
                lines = self._ocr_chat(hwnd)
            self._ui_log(f"[{ch}] 识别 {len(lines)} 条消息")
            self._process(ch, lines)

        # 3) 关闭大聊天窗口
        if self.running:
            sx, sy = l + CLOSE_BTN[0], t + CLOSE_BTN[1]
            sendinput_click(sx, sy)
            time.sleep(0.5)
            self._ui_log("本轮结束，已关闭聊天窗口")

    def _ocr_chat(self, hwnd):
        g = grab_printwindow(hwnd, 1030)
        if not g:
            return []
        sw, sh, rgb = g
        # 只扫消息显示区（绿块）：小聊天框/系统信息框是静态 UI，不随频道切换变化，
        # 不扫它们——省 OCR 时间，也从源头避开了系统框串台
        x0, y0, x1, y1 = CHAT_REGION
        y0, y1 = max(0, y0), min(sh, y1)
        x0, x1 = max(0, x0), min(sw, x1)
        if y1 <= y0 or x1 <= x0:
            return []
        crop = bytearray()
        for y in range(y0, y1):
            crop.extend(rgb[y * sw * 3:(y + 1) * sw * 3])
        img = Image.frombytes("RGB", (sw, y1 - y0), bytes(crop)).crop((0, 0, x1 - x0, y1 - y0))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        if self._ocr_engine is None:
            from rapidocr_onnxruntime import RapidOCR
            self._ocr_engine = RapidOCR()
        result, _ = self._ocr_engine(buf.getvalue())
        items = []
        dropped = 0
        if result:
            for line in result:
                text = line[1].strip()
                box = line[0]
                if text and box:
                    # 安全网：系统信息框内容（【系统】你得到了…）渗过 x240 边界时
                    # 按文本特征整行丢弃，不让它串进频道消息
                    if SYSTEM_LINE_RE.match(text):
                        dropped += 1
                        continue
                    x, y = float(box[0][0]), float((box[0][1] + box[2][1]) / 2)
                    items.append((y, x, text))
        if dropped:
            self._ui_log(f"过滤系统信息框行 {dropped} 行（文本特征）")
        return _merge_messages(items)

    def _process(self, ch, lines):
        mode = self.mode_var.get()
        cur_norms = [_norm_line(s) for s in lines]
        if mode == "mode1":
            prev = self._prev_lines.setdefault(ch, None)
            if self._first_cycle or prev is None:
                self._prev_lines[ch] = set(cur_norms)
                self._ui_log(f"[{ch}] 首轮记录基线 {len(lines)} 条（不推送）")
                return
            # 新消息 = 归一化后与上轮任一行相似度 < 0.75 或非子串包含的行
            new_lines = [s for s, n in zip(lines, cur_norms) if _is_new(n, prev)]
            self._prev_lines[ch] = set(cur_norms)
            if new_lines:
                self._ui_log(f"[{ch}] 新增 {len(new_lines)} 条，汇总推送中…")
                self._push_batch(ch, new_lines)
            else:
                self._ui_log(f"[{ch}] 无新消息")
        else:
            kws, pats = self._parse_keywords()
            if not kws:
                self._ui_log(f"[{ch}] 模式2 未设关键词，仅记录")
                self._seen_lines[ch] = set(cur_norms)
                return
            seen = self._seen_lines.setdefault(ch, set())
            hits = []
            for s, n in zip(lines, cur_norms):
                if not _is_new(n, seen):
                    continue   # 已见过的行（含 OCR 波动）不重推
                seen.add(n)
                if _kw_matches(s, kws, pats):
                    hits.append(s)
            if hits:
                self._ui_log(f"[{ch}] 本轮 {len(lines)} 条，关键词命中 {len(hits)} 条，汇总推送中…")
                if self.sound_var.get():
                    # 本机声音提示（后台线程响，不阻塞监控循环）
                    threading.Thread(target=play_alert, daemon=True).start()
                self._push_batch(ch, hits, title=f"QQ幻想/{ch}（关键词命中{len(hits)}条）")
            else:
                self._ui_log(f"[{ch}] 本轮 {len(lines)} 条，关键词 0 命中")

    def _parse_keywords(self):
        """解析关键词串：分隔符统一成半角逗号再切分——中文输入法的全角逗号「，」
        和顿号「、」与英文半角「,」都能识别。裸词/短语=字面包含（忽略大小写），
        正则（/…/ 包裹）=re.search。例：精炼粉,/龙.*卡/,主幻"""
        raw = self.kw_var.get()
        for sep in ("，", "、", "､"):   # 全角逗号/顿号/半角片假名中点 → 半角逗号
            raw = raw.replace(sep, ",")
        kws, pats = [], []
        for k in raw.split(","):
            k = k.strip()
            if not k:
                continue
            if k.startswith("/") and k.endswith("/") and len(k) > 2:
                try:
                    pats.append(re.compile(k[1:-1], re.IGNORECASE))
                except re.error:
                    pats.append(None)   # 正则写错退化为字面匹配，不崩
            else:
                pats.append(None)
            kws.append(k)
        return kws, pats

    def _show_regex_help(self):
        """正则示例弹窗：点「填入」把该正则追加到关键词框（逗号自动补），
        可连点多个再手动微调；不用背语法"""
        dlg = tk.Toplevel(self.root)
        dlg.title("正则示例（点「填入」追加到关键词框，填完手动微调）")
        dlg.geometry("640x470")
        dlg.transient(self.root)
        dlg.grab_set()
        ttk.Label(dlg, text="常用语法速查：.* = 任意多个字　| = 或　^ = 开头　$ = 结尾　"
                  "\\d = 数字　.{2} = 恰好 2 个字　——不用 /…/ 包裹的就是字面匹配"
                  ).pack(pady=(8, 2), anchor=tk.W, padx=12)
        ttk.Label(dlg, text="点「填入」追加到关键词框末尾（前面自动补逗号），"
                  "填完直接改框里的字即可"
                  ).pack(pady=(0, 6), anchor=tk.W, padx=12)
        status = ttk.Label(dlg, text="", foreground="#9ACD32")
        status.pack(pady=(0, 6))

        def fill(pat):
            cur = self.kw_var.get().strip()
            self.kw_var.set((cur + "," + pat) if cur else pat)
            status.config(text=f"已填入关键词框：{pat}")

        for group, items in REGEX_GROUPS:
            ttk.Label(dlg, text=group, font=("Microsoft YaHei", 10, "bold")
                      ).pack(anchor=tk.W, padx=12, pady=(8, 2))
            for desc, pat in items:
                row = ttk.Frame(dlg)
                row.pack(fill=tk.X, padx=12, pady=2)
                ttk.Label(row, text=f"{desc}：", width=36
                          ).pack(side=tk.LEFT)
                ttk.Label(row, text=pat, font=("Consolas", 10)
                          ).pack(side=tk.LEFT, padx=6)
                ttk.Button(row, text="填入", width=6,
                           command=lambda p=pat: fill(p)
                           ).pack(side=tk.LEFT)
        ttk.Button(dlg, text="完成", command=dlg.destroy
                   ).pack(pady=8)

    def _push_batch(self, ch, lines, title=None):
        """每轮每频道只推一条汇总：把该轮所有新消息打包成一条多行推送，
        避免一条消息一条推送刷屏。队列存 (ch, title, body) 三元组。"""
        if not lines:
            return
        if title is None:
            title = f"QQ幻想/{ch}（{len(lines)}条新消息）"
        # 正文上限 40 行，超了截断留提示（防极端刷屏）；每行剥掉频道标记前缀
        #（标题已带频道，正文只留「玩家昵称:内容」）
        body_lines = [_strip_channel_prefix(s) for s in lines[:40]]
        if len(lines) > 40:
            body_lines.append(f"…（还有 {len(lines) - 40} 条）")
        body = "\n".join(body_lines)
        with self._push_lock:
            self._push_queue.append((ch, title, body))
        self._wake_pusher()

    def _wake_pusher(self):
        if self._pusher_worker is None or not self._pusher_worker.is_alive():
            self._pusher_worker = threading.Thread(target=self._pusher_loop,
                                                   daemon=True)
            self._pusher_worker.start()

    def _pusher_loop(self):
        while True:
            try:
                with self._push_lock:
                    if not self._push_queue:
                        break   # 队列空，worker 退出（停止时的补发由 _drain_push_queue 负责）
                    ch, title, body = self._push_queue[0]
                ok, detail = push_with_retry(bark_push,
                                             self.bark_srv_var.get(),
                                             self.bark_key_var.get(),
                                             title, body, log_cb=self._ui_log)
                with self._push_lock:
                    if self._push_queue and self._push_queue[0] == (ch, title, body):
                        self._push_queue.pop(0)
                if not ok:
                    if not self.running:
                        break   # 监控已停止：交给 _drain_push_queue 补发，worker 退出防重复推送
                    # 本轮重试全失败：留队列，10 秒后再试（监控期间无限重试直到成功）
                    time.sleep(10)
            except Exception as e:
                self._ui_log(f"推送线程异常: {type(e).__name__}: {e}")
                time.sleep(5)

    def _drain_push_queue(self, attempts=3, delays=(5, 15)):
        """把未送达的推送逐条重发（停止监控时后台跑；关窗时快速跑一次 attempts=1）"""
        with self._push_lock:
            q, self._push_queue = self._push_queue, []
        if not q:
            return
        self._ui_log(f"补发队列：还有 {len(q)} 条未送达，逐条重试…")
        for ch, title, body in q:
            ok, detail = push_with_retry(bark_push,
                                         self.bark_srv_var.get(),
                                         self.bark_key_var.get(),
                                         title, body,
                                         attempts=attempts, delays=delays,
                                         log_cb=self._ui_log)
            if not ok:
                with self._push_lock:
                    self._push_queue.append((ch, title, body))

    def _ui_log(self, msg):
        # 频道名着色：[家族]/【世界】 等命中频道 tag，其余按普通色
        pos = 0
        for m in self._tag_re.finditer(msg):
            if m.start() > pos:
                self.txt.insert("end", msg[pos:m.start()])
            self.txt.insert("end", m.group(1), (f"ch_{m.group(1)}",))
            pos = m.end()
        if pos < len(msg):
            self.txt.insert("end", msg[pos:])
        self.txt.insert("end", "\n")
        self.txt.see("end")
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
        except Exception:
            pass


def main():
    if not is_admin():
        relaunch_as_admin()
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
