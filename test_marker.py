# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, r"E:\off\ffo-probe")
from ffo_chat import _is_channel_marker

cases = [
    ("【家族】阿拉丁神登:", True),
    ("[家族]阿拉丁神登:", True),
    ("【家族阿拉丁神登:", True),      # 后括号丢失
    ("〈家族〉阿拉丁神登:", True),      # 括号变形
    ("（家族）阿拉丁神登:", True),      # 括号变形
    ("家族】阿拉丁神登:", True),        # 前括号丢失
    ("[主幻智慧卡+5]［龙翼越宝】", False),  # 物品方括号
    ("[精炼粉]", False),
    ("青羽神霄：水果末班车", False),
    ("【世界】韩云舒：水果顺便来", True),
    ("阿拉丁神登:白天没时间玩", False),
]
ok = True
for text, want in cases:
    got = _is_channel_marker(text)
    mark = "OK" if got == want else "FAIL"
    if got != want:
        ok = False
    print(f"  [{mark}] {text!r} -> {got} (want {want})")
print("ALL PASS" if ok else "SOME FAILED")
