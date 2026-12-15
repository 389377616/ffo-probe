# -*- coding: utf-8 -*-
"""test_retry.py — 推送重试机制单测：失败重试留痕、成功即止、全失败返回 False"""
import sys, time
sys.path.insert(0, r"E:\off\ffo-probe")
from ffo_chat import push_with_retry

logs = []

def fake_pusher(server, key, title, body):
    logs.append(("call", title))
    if fake_pusher.calls < 2:
        fake_pusher.calls += 1
        return False, f"网络超时 #{fake_pusher.calls}"
    return True, "HTTP 200 success"

fake_pusher.calls = 0

# 1) 前两次失败第三次成功 → True，每次尝试都有留痕
ok, detail = push_with_retry(fake_pusher, "srv", "key", "t1", "b1",
                             attempts=3, delays=(0, 0), log_cb=lambda m: logs.append(("log", m)))
assert ok is True, "should succeed on 3rd attempt"
calls = [l for l in logs if l[0] == "call"]
logs_only = [l[1] for l in logs if l[0] == "log"]
assert len(calls) == 3, f"expected 3 attempts, got {len(calls)}"
assert any("第 1/3 次" in m for m in logs_only), "first failure should be logged"
assert any("第 2/3 次" in m and "重试中" in m for m in logs_only), "second failure logged with retry hint"
assert any("第 3 次尝试" in m for m in logs_only), "success attempt logged"
print("  [OK] retry-then-success: 3 attempts, all logged")

# 2) 全部失败 → False，返回最后错误，尝试次数=attempts
fake_pusher.calls = 0
logs.clear()
def always_fail(server, key, title, body):
    return False, "服务器 500"
ok, detail = push_with_retry(always_fail, "srv", "key", "t2", "b2",
                             attempts=2, delays=(0, 0), log_cb=lambda m: logs.append(m))
assert ok is False and "服务器 500" in detail, "should return last error"
assert len(logs) == 2 and any("留队列待补发" in m for m in logs), "failures logged with queue hint"
print("  [OK] all-fail: returns False + last error, logged")

print("ALL PASS")
