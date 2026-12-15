# -*- coding: utf-8 -*-
"""test_merge.py — 消息组装/断句单测：OCR 读歪标记 + 合并框切分（真实日志样例）"""
import sys
sys.path.insert(0, r"E:\off\ffo-probe")
from ffo_chat import _merge_messages, _marker_span, _split_merged_row

cases = [
    # (输入行 [(y, x, text)], 期望消息数, 期望包含子串)
    # 正常：标记行 + 内容行
    ([(330, 250, "【世界】商人龙啸：淘宝"), (348, 320, "抖音搜幻想低价")], 1,
     "【世界】商人龙啸：淘宝抖音搜幻想低价"),
    # 跨行消息：标记行 + 续行
    ([(330, 250, "【家族】长老星竹:招两个人"), (348, 300, "快来")], 1,
     "【家族】长老星竹:招两个人快来"),
    # OCR 把【世界】读成「泄界人」→ L4 模糊，剥掉读歪部分
    ([(330, 250, "泄界人，商人龙啸：淘"), (348, 320, "宝抖音搜")], 1,
     "商人龙啸：淘宝抖音搜"),
    # OCR 把【系统】读成「糸统」→ L4 模糊
    ([(330, 250, "糸统你得到了天魔徽记")], 1, "你得到了天魔徽记"),
    # 合并框：OCR 把「还有人不」+「家族工…」两行并成一个框（行首无标记）→ 切两条
    ([(330, 250, "还有人不家族工小窝·的西瓜：千年")], 2,
     "家族工小窝·的西瓜：千年"),
    # 合并框：连发同玩家重复前缀 → 切两条
    ([(330, 250, "家族小艺小艺：6家族小艺小艺：打")], 2,
     "家族小艺小艺：打"),
    # 两条独立消息
    ([(330, 250, "【世界】白：天魔来个"), (348, 250, "【世界】妖月：1呵呵")], 2,
     "妖月：1呵呵"),
]

ok = True
for lines, want_n, want_sub in cases:
    got = _merge_messages([(y, x, t) for y, x, t in lines])
    n_ok = len(got) == want_n
    sub_ok = any(want_sub in m for m in got)
    mark = "OK" if (n_ok and sub_ok) else "FAIL"
    if not (n_ok and sub_ok):
        ok = False
    print(f"  [{mark}] n={len(got)} (want {want_n}) :: {got}")
print("ALL PASS" if ok else "SOME FAILED")
