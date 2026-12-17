# -*- coding: utf-8 -*-
"""test_prefix.py — 推送正文剥频道前缀单测（标题已带频道，正文只留玩家昵称:内容）"""
import sys
sys.path.insert(0, r"E:\off\ffo-probe")
from ffo_chat import _strip_channel_prefix

cases = [
    # (消息, 期望正文)
    ("【世界】商人龙啸：淘宝抖音搜", "商人龙啸：淘宝抖音搜"),
    ("[家族]长老星竹:招两个人", "长老星竹:招两个人"),
    ("（家族）长老星竹:招两个人", "长老星竹:招两个人"),
    ("【系统】你得到了天魔徽记", "你得到了天魔徽记"),
    ("【世界】白：天魔来个叫怪的有没有62以下", "白：天魔来个叫怪的有没有62以下"),
    # 无括号的模糊读歪标记剥不干净，保留原文（去重靠消息组装，不受影响）
    ("泄界人，商人龙啸：淘", "泄界人，商人龙啸：淘"),
    # 正常消息（无频道前缀）原样保留
    ("出售系统崩坏卡", "出售系统崩坏卡"),
    ("", ""),
]
ok = True
for text, want in cases:
    got = _strip_channel_prefix(text)
    mark = "OK" if got == want else "FAIL"
    if got != want:
        ok = False
    print(f"  [{mark}] {text!r} -> {got!r} (want {want!r})")
print("ALL PASS" if ok else "SOME FAILED")
