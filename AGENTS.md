# AGENTS.md — QQ幻想聊天监控推送工具（ffo-probe）工程规则

> **项目定位**：这是一个**独立的游戏辅助小工具**（单 exe 交付），**不是 dsh 插件**。
> 仓库 389377616/ffo-probe 是它自己的独立项目：tag 用普通语义版本（vX.Y.Z），
> Release 资产就是 exe 本体。不适用 dsh 插件规范（插件ID_v版本号命名、tgz 直链
> 安装包、market 发布）——别按插件思路接手或发布。

## 项目用途

为腾讯 QQ幻想Online（6.09 官方版，`qqffo.exe`）做聊天监控辅助工具：
鼠标点击驱动游戏界面（打开大聊天窗口、切换频道）+ PrintWindow 抓图 + RapidOCR 识别聊天内容
+ 按两种模式（新消息推送 / 关键词匹配推送）通过 Bark 推送到 iPhone。
最终交付形态：**单 exe，任意 Windows 电脑可用**。

## 环境事实

- 本机 Python 3.14.7（`py -3`），工作目录 `E:\off\ffo-probe\`
- pip 必须用清华镜像：`py -3 -m pip install <pkg> -i https://pypi.tuna.tsinghua.edu.cn/simple`
- 游戏以 High 完整性（管理员）运行，带 TP 反作弊（TenProtect）
- 控制台中文 GBK 乱码，判定靠 ASCII 图 + 数字
- 本机 GitHub 推送通道：git 直连 / Node REST API（gh-push.mjs + E:\an\github-token）/ 本地中继 127.0.0.1:8787，哪个通用哪个

## 包管理与安装

- 依赖：`pywin32`、`Pillow`、`rapidocr-onnxruntime`、`onnxruntime`（打包时 PyInstaller 自动收集）
- 安装：`py -3 -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple`

## 构建命令（单 exe）

```
py -3 -m PyInstaller --onefile --windowed --collect-all rapidocr_onnxruntime --collect-all onnxruntime --distpath E:\off\ffo-probe\dist --workpath E:\off\ffo-probe\build_ffo E:\off\ffo-probe\ffo_chat.py
```

产物：`dist\ffo_chat.exe`（约 106MB）。`--windowed` 保证运行时无黑窗。

## 测试/验证命令

- 语法检查：`py -3 -m py_compile ffo_chat.py`
- 提权运行包装器（游戏 High 完整性，UIPI 要求）：`py -3 elev_run.py <目标脚本>`——非管理员时弹 UAC，提权子进程 stdout 重定向到 elev_run.log
- 需要真实点击的脚本必须提权运行；纯 OCR 脚本不需要
- 频道坐标逐个测试：`py -3 elev_run.py test_channels.py`（用户在游戏里肉眼确认每个频道点开对不对）
- 聊天窗打开判定验证：`py -3 elev_run.py test_open_check.py`
- 消息组装/去重单元测试：`py -3 test_marker.py`、`py -3 test_dedup.py`、`py -3 test_merge.py`
- 关键词解析/正则单测：`py -3 test_keywords.py`
- 推送重试机制单测：`py -3 test_retry.py`
- 推送正文剥前缀单测：`py -3 test_prefix.py`

## 代码风格约定

- 全中文注释/docstring，界面文案简体中文
- 坐标全部内置在 ffo_chat.py 顶部常量区（OPEN_BTN / CLOSE_BTN / CHANNELS / CHAT_REGION），不写文件、不暴露给用户
- OCR 只扫消息显示区 CHAT_REGION（绿块）：小聊天框/系统信息框是静态 UI，不随频道切换变化，不扫（v1.3.3 定稿）；渗过 x240 边界的系统行用 SYSTEM_LINE_RE 文本特征整行丢弃
- 正则示例库 REGEX_GROUPS 内置在常量区（物品类/频道类/组合技巧三组），界面「正则示例」按钮弹窗展示，点「填入」追加到关键词框——新增示例改这个常量即可
- 日志双写：界面输出框（临时）+ `ffo_chat.log`（exe 旁边持久保存）——注意 onefile exe 里 `__file__` 指向临时解压目录，路径必须用 `sys.executable` 目录（`getattr(sys, "frozen", False)` 判定）
- 配置持久化到 exe 旁边的 `ffo_chat_config.json`，启动自动加载
- 涉及 Windows API 的部分用 ctypes（win32gui/win32con 辅助），SendInput 结构体按虚拟屏幕归一化（GetSystemMetrics 76-79），**不要硬编码分辨率**
- 改完必须跑：编译检查 → 相关单元测试 → 重建 exe → 用户实测

## 改完必须跑的验证步骤

1. `py -3 -m py_compile ffo_chat.py` 编译通过
2. 相关单元测试（test_marker.py / test_dedup.py）全过
3. 重建 exe（构建命令）
4. 涉及点击/识别逻辑的改动：提权实测（elev_run.py 跑验证脚本），用户在游戏里确认画面反应
5. 汇报结果让用户确认，不要只说"改好了"

## 推送 GitHub 流程（每次推送必须遵守）

- 每次推送 GitHub **必须同步更新并一起推送**：AGENTS.md / DECISIONS.md / PROJECT_STATE.md / TASKS.md / CHANGELOG.md + 源码 + 相关单测——文档和代码永远同一 commit，不允许只推代码不推文档
- 推送渠道按顺序试：① git 直连；② Node REST API（gh-push.mjs + E:\an\github-token）；③ 本地中继 127.0.0.1:8787
- 打 tag 时用普通语义版本（vX.Y.Z）——本仓库不是 dsh 插件，没有「插件ID_v版本号」规范；
  tag 必须配 GitHub Release；exe 交付物作为 Release 资产上传（upload_asset.mjs，走 uploads.github.com）
- 推送后从 GitHub 拉回文档做字节级比对（MD5），确认线上=本地

## 不要随意改动的目录/文件

- `dist\` —— 构建产物目录（ffo_chat.exe 是交付物）
- `build_ffo\` —— PyInstaller 临时目录，随时可删
- `elev_run.py` / `kill_pid.py` —— 调试基础设施（提权包装器/提权杀进程），逻辑敏感，改前想清楚
- `verify.py`、`ffo_mouse_probe.py`、`move_retry.py` 等历史探针脚本 —— 保留作根因证据链，不要删
- 记忆库（memory_*）里的坐标/踩坑记录 —— 与代码常量冲突时以代码为准并同步更新记忆
