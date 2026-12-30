# Zhao Kling Anime Director

**MARIOZHAOFAN** · v4.5.2 · [MIT](LICENSE)

面向可灵 4.5 Preview 的动画导演 Skill。把一句想法、剧本或指定首尾帧编排成 3–45 秒的二维、2.5D 动画视频提示词。单独写一场戏可以直接开始，连续制作时能从上一段实际采用的画面接戏。

[下载安装包](https://github.com/mariozhaofan-pixel/zhao-kling-anime-director/releases/latest) · [使用入口](SKILL.md) · [分段制作](references/mario-project.md) · [更新记录](CHANGELOG.md)

## 安装

1. 从 Release 下载 `zhao-kling-anime-director-v4.5.2.zip`，解压并保留最外层的 `zhao-kling-anime-director` 文件夹。用同页的 SHA-256 文件核对压缩包。
2. 将该文件夹放入支持 Agent Skills 的宿主目录。例如 Codex 个人目录可以是 `~/.codex/skills/zhao-kling-anime-director/SKILL.md`。同名目录已有改动时先备份，避免混装。重开会话后点名调用。
3. 完整稿检查使用 Python 3.10 以上版本的标准库。本地合板或换格另用 `python -m pip install "Pillow>=10.1"`。取指定视频画格另需 FFmpeg、ffprobe。高清处理由宿主的 ImageGen 完成。写普通提示词无需安装视频工具、接入云端或创建项目。

也可将仓库直接克隆到新的技能目录。

```sh
git clone https://github.com/mariozhaofan-pixel/zhao-kling-anime-director.git ~/.codex/skills/zhao-kling-anime-director
```

## 试一场戏

> 使用 $zhao-kling-anime-director。纯文生，12 秒手绘动画，九段分镜。打烊前，师傅叫小徒弟把最后一盏灯关掉。小徒弟听见门外那个人的脚步，手却移到另一只开关上。让观众比师傅早一拍发现是谁回来了。只交视频词。

需要导演选择表演时，先决定人物想得到什么、什么改变了动作、镜头该留给谁。静物、空镜、忠实转写和普通动作不套人物戏。新稿写法未定时只问一次，同稿延续已有选择。

| 希望控制什么 | 选用写法 |
|---|---|
| 每个切点和构图 | 九段精准分镜，栏目只写名称，镜头保留 CUT 编号和时码 |
| 事件的时间与情绪起伏 | 剧本故事流 |
| 一段最简文字 | 极简单段 |
| 一个动作怎样带出下一个 | 物性与因果 |
| 听到什么才改变画面 | 声音驱动 |
| 一条不切断的摄影路径 | 一镜到底 |
| 下游程序需要结构化字段 | JSON |

## 让观众在恰当的时刻看懂

> 十秒二维故事流。送徒弟上船时，师父突然按住琴箱。先让人以为他要留她，翻掌时才露出藏在手心的护指。临别只说一句“走吧”。具体怎么切由你决定，翻掌到戴好护指要在同一幅里看清。

[看渡口送行的完整写法](references/story-flow.md#同一只手的两种意思)。复杂戏可用一两句统领观看顺序。用 [arc](references/chain.md#让观众改观的一刻) 核对正片里的铺垫、转折和落幅。普通戏仍可直接进入剧情。指定字符上限时可按最终正文检查，未指定不额外限字。

## 首尾帧双板

需要同时稳定环境和人物时，按[双板操作指南](references/dual-board.md)逐张做场景、道具和参考图，用 `scripts/board.py` 在本地合成首板。尾帧单独使用角色板。0–0.5 秒放首板，0.5–1 秒放角色板，1 秒切入全屏剧情。10 秒正片生成 11 秒，交生成原片，不自动剪头或转码。实际切点取决于返片。

> 用双板做 10 秒正片，九段分镜。首板需要一张车站全景、一张裂了角的怀表和一张站台雨光参考。分开制图再本地合板，尾板沿用已定的检票员角色板。先给我看资产安排。

## 从一段接到下一段

只做文字续写，沿用已定结尾。已有实际返片，先直接看原片和用户确认的剪点。实际状态决定下一拍，清晰的早一帧可以只管脸、手势或画风。需要另制下一段首帧时，每次先提议时码、取图区域、选择理由和处理次数。**用户明确同意后**才取一帧或局部，用 ImageGen 保留原画风恢复高清单图。按下一镜需要更新任意一格或多格，也可保留整板。更好的真实全景能替代旧全景，道具局部可单独换，其他格与角色板保持原样。每轮都核对姿态、空间、道具、人物身份和画风。

[选帧与出图操作](references/next-frame.md) · [首帧与实投经验](references/production-continuity.md) · [表演与接戏](references/mario-rehearsal.md)

## 程序负责哪一部分

[完整稿的实际命令与示例](references/chain.md)使用 `scripts/kling_chain.py`。每段独立保存委托和版本，按难点提供所需资料，再依次锁定原词和导演决定、排时间、定场面、编译、复读、交净稿。可以按阶段恢复或局部回退。缺资料、依据变化或有未完成项时，正式入口停止。只改已验收稿的一处可用 `patch` 核对允许的字节变化。咨询、试戏、局改和纯转格式保留轻量路径。

检查器能复核时间、引文、镜次和已指定的条件。工具输出内容不能证明模型读懂了它。导演判断依赖实际看片和复读。脚本无法验证宿主的真人身份、阻止直接聊天，也不代用户投稿、扣费或判定成片合格。不要把用户的工作记录、媒体或同意记录提交到仓库。

## 本地验证

在技能根目录运行以下命令。Windows 可用 `python`，macOS 或 Linux 可换成 `python3`。媒体测试只使用临时合成测试图案。缺少 FFmpeg、ffprobe 或 Pillow 时，相应媒体用例会标为跳过。

```sh
python -X utf8 -IB maintenance/freeze_sources.py
python -B -m unittest discover -s tests -v
```

本项目为独立工具，与可灵、Midjourney 及其他图像或视频生成平台无官方隶属关系。MIT 许可覆盖仓库内容，外部平台服务和用户素材各按其实际授权使用。
