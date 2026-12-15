# -*- coding: utf-8 -*-
"""test_keywords.py — 正则关键词解析与命中判定单测（无需 GUI）"""
import sys
import types
sys.path.insert(0, r"E:\off\ffo-probe")
from ffo_chat import App, _kw_matches

# 伪造 self：_parse_keywords 只用 self.kw_var.get()
def fake_app(kw_text):
    return types.SimpleNamespace(
        kw_var=types.SimpleNamespace(get=lambda: kw_text))

cases = [
    # (关键词串, 消息, 应命中)
    ("精炼粉,/龙.*卡/,主幻", "【家族】x:[精炼粉]", True),        # 字面命中
    ("精炼粉,/龙.*卡/,主幻", "【世界】y:龙翼越宝卡一套", True),     # 正则命中
    ("精炼粉,/龙.*卡/,主幻", "【世界】y:仙器灭风", False),        # 都不命中
    ("/精炼.*/,主幻", "【家族】z:[主幻智慧卡+5]", True),          # 纯正则
    ("/[/,主幻", "【家族】z:[精炼粉]", False),                   # 正则写错退化字面（消息无字面串，不命中但不崩）
    ("精炼粉，主幻", "【家族】z:[精炼粉]", True),                 # 中文逗号兼容
    ("  , 精炼粉  ,", "【家族】z:[精炼粉]", True),               # 空项/空白容错
    ("精炼粉、主幻", "【家族】z:[精炼粉]", True),                # 顿号分隔（中文输入法）
    ("Dragon,精炼粉", "【世界】y:dragon card", True),            # 英文关键词忽略大小写
    ("/dragon/", "【世界】y:Dragon card", True),                # 正则也忽略大小写
]
ok = True
for kws_raw, msg, want in cases:
    kws, pats = App._parse_keywords(fake_app(kws_raw))
    got = _kw_matches(msg, kws, pats)
    mark = "OK" if got == want else "FAIL"
    if got != want:
        ok = False
    print(f"  [{mark}] kws={kws!r} msg={msg!r} -> {got} (want {want})")
print("ALL PASS" if ok else "SOME FAILED")
