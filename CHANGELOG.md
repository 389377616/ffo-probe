# CHANGELOG / 更新日志

## v1.4.6 — 2026-12-17
Push log body detail + mid-row channel name split / 推送日志正文详情 + 行中频道名切分

- Push OK log now lists the body line by line; a channel name appearing mid-row followed by a bracket or a colon within 8 chars (name+player+:+content structure) now splits into a separate message / 推送日志逐行打印正文；行中频道名后带括号或名后 8 字内出现冒号（频道名+昵称+:+内容结构）即切分新消息

## v1.4.5 — 2026-12-17
Clean push body + no stale window binding / 推送正文精简 + 不保存旧窗口绑定

- Push body now strips the channel prefix (title already carries the channel) — body shows only "player: message" / 推送正文剥掉频道标记前缀，标题已带频道，正文只留「玩家昵称:内容」
- Config no longer saves the bound window handle — after a game restart the old hwnd is dead and showing "bound" misleads; re-bind on every launch / 配置不再保存绑定窗口：游戏重启后旧句柄失效不再误导，每次启动重新绑定

## v1.4.4 — 2026-12-15
Longer alert / 声音提示加长

- Local alert now loops ~10 seconds (two-tone group × 16) instead of two short beeps / 本机声音提示改为循环鸣响约 10 秒（两声一组 × 16 组），不再两声即停

## v1.4.3 — 2026-12-15
Local sound alert on keyword hit / 模式2 命中本机声音提示

- Mode 2 now beeps locally (880Hz→1175Hz, two tones) when keywords hit, toggleable via "命中发声" checkbox (default on); unchecked = Bark push only / 模式2 命中关键词时本机响两声，「命中发声」勾选框控制（默认开），不勾选只推 Bark

## v1.4.2 — 2026-12-15
Visible push retry / 推送重试留痕可见

- Every push attempt is now logged ([PUSH FAIL 1/3] retrying… → [PUSH OK 3rd attempt]) instead of silent until the final failure; worker exits cleanly when monitoring stops to avoid double-pushing / 每次推送尝试都留痕（不再静默），监控停止时 worker 退出防重复推送

## v1.4.1 — 2026-12-15
Batched push / 每轮汇总推送

- Each round now pushes ONE summarized notification per channel (title shows count, body lists all new messages) instead of one push per message / 每轮每频道只推一条汇总（标题带条数，正文列全轮新消息），不再逐条刷屏

## v1.4.0 — 2026-12-15
Message splitting v2 / 消息断句 v2

- Channel marker detection now has 5 layers incl. fuzzy line-start matching (OCR misreads like 泄界人=【世界】, 家族工=【家族】 no longer merge into the previous message); OCR merged multi-line boxes are split in-row (channel name + bracket char / repeated player prefix) / 频道标记判定加到五层（行首模糊容错读歪的标记），OCR 合并框行内切分——不再出现「好几条信息被合成一条」

## v1.3.3 — 2026-12-15
Green-only OCR region / 只扫消息显示区

- OCR now scans only the message display area (x240-740): the small chat box and system info box are static UI that never changes with channel switches — not scanning them is faster and avoids contamination at the source; system lines that bleed past x240 are dropped by text pattern / OCR 只扫消息显示区（x240-740）：小聊天框/系统信息框是静态 UI 不扫，更快且从源头避开串台；渗过边界的系统行按文本特征丢弃

## v1.3.2 — 2026-12-15
System info box filter coordinate fix / 系统信息框过滤坐标修正

- OCR crop now starts at x=40 (captures the whole system info box); filter uses window-absolute box left edge < 210 — v1.3.1 wrongly used cropped coordinates, which would have dropped channel markers / OCR 裁剪左缘扩到 x=40 把系统框整个框进来，过滤按窗口原始坐标左缘 <210；v1.3.1 误用裁剪坐标会误杀频道标记

## v1.3.1 — 2026-12-15
System info box contamination fix / 修复系统信息框串台

- OCR results now drop lines whose box left edge < 210 (bottom-left system info box), which previously merged into channel messages on the same row and got pushed as fake chat / OCR 结果按框左缘 <210 过滤系统信息框行（此前与频道消息同行会串台被误推）

## v1.3.0 — 2026-12-15
Three-feature build: push retry + redelivery queue, regex keywords, channel color-coded output / 三功能版：推送重试与补发队列、正则关键词、输出框频道着色

- Push reliability: background pusher retries 3× (5s/15s backoff); undelivered pushes stay in a queue and are redelivered on stop/close — no push is lost / 推送可靠性：后台推送线程 3 次重试（5s/15s 退避），未送达进补发队列，停止/关窗时补发，消息不丢
- Regex keywords: `/…/` wrapped terms use re.search; separators accept half/full-width comma and 顿号; English keywords case-insensitive; startup lists parsed keywords / 关键词支持正则（/…/），分隔符兼容中英文逗号/顿号，英文忽略大小写，启动列出解析结果
- Channel color coding in output box: [家族]/【世界】 highlighted orange / 输出框频道着色
- Regex examples button: 8 built-in game-scenario patterns, click to fill into keyword box / 正则示例按钮：内置 8 个游戏场景示例，点「填入」追加
- Unit tests: test_marker / test_dedup / test_keywords (new) all pass / 单元测试全过

## v1.2.0 — 2026-12-15
Duplicate-push fix + channel-switch verification / 重复推送修复 + 频道切换验证

- Substring-containment dedup + similarity threshold lowered to 0.75 / 子串包含去重 + 阈值降到 0.75
- Frame-signature check before/after channel click (3 retries, content fallback) / 频道点击前后帧签名对比验证切换（3 次重试 + 内容兜底）

## v1.1.0 — 2026-12-15
Initial public release of the packaged tool / 打包工具首次公开发布
