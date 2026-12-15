# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, r"E:\off\ffo-probe")
from ffo_chat import _is_new, _norm_line

# 场景：同一条消息两轮 OCR——第1轮读到玩家名行，第2轮漏读玩家名行
a = _norm_line("呆呆的初行者jG20124252【[蓝]草花9][精炼粉][主幻智慧卡+5][龙翼越宝][仙器·灭风]一套房出售")
b = _norm_line("【[蓝]草花9][精炼粉][主幻智慧卡+5][龙翼越宝][仙器·灭风]卖一套")
print("substring dedup:", _is_new(a, {b}), "(应为 False——b 是 a 的漏读版)")
print("substring dedup rev:", _is_new(b, {a}), "(应为 False)")
c = _norm_line("【世界】韩云舒：水果顺便来")
print("different msg:", _is_new(c, {a, b}), "(应为 True)")
# 干净漏读场景：子串包含
d = _norm_line("【家族】长老星竹:招两个人")
e = _norm_line("长老星竹:招两个人")
print("clean substring:", _is_new(d, {e}), "(应为 False)")
