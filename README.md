# Vlog Cut

把一天的原片和喜欢的歌放进文件夹，交给 Codex 剪成一支横屏 Vlog。第一声鼓响，播放器贴着路面浮现。音乐进入副歌，画面切到旅途中最值得停留的那一刻。

A Codex skill for editing local footage into a story-driven vlog with beat-synced cuts, a perspective music player and bilingual captions.

## 用法

在工作目录新建 `VlogInbox`，将本期视频和配乐放进去。安装后，在 Codex 中输入一句话即可开始剪辑。

> 用 $vlog-cut 剪这一期。保留车站报站声，副歌第一次响起时切到车窗外的全景。

也可以直接指定视频和音乐所在的文件夹。初剪由脚本生成，Codex 根据选镜图、试听结果和你的要求调整故事、节奏与文字。素材和工程保存在本机，脚本不会自动发布成片。

| 剪辑环节 | 处理方式 |
| --- | --- |
| 选镜与时间 | 按拍摄时间整理素材，跳过重复等待，用动作、表情和现场声交代时间变化 |
| 音乐入场 | 每首歌首次响起时，在实拍上叠加约 4–6 秒的透视播放器。封面、歌名、歌手和进度取自本地文件，长标题滚动显示 |
| 画面跟踪 | 用光流跟踪锚点，支持四角定位和前景遮挡。缺少专辑封面时取当前镜头的画面 |
| 鼓点与高潮 | 分析 BPM、鼓点和能量变化，试听确认重拍，让关键动作和场景揭示落在音乐上 |
| 转场与声音 | 以直切为主，在场景变化时少量使用擦除、分屏或快门转场。保留对白、声桥和环境声 |
| 排版与交付 | 中英双语字幕、照片章卡、两版封面、章节时间及 YouTube 简介 |

## 安装

准备 Python 3.10+、FFmpeg 和 FFprobe。建议 FFmpeg 6+，需包含 libx264、AAC、PNG 和 MP3 编码器。中文字体可用思源黑体、Noto Sans CJK SC、微软雅黑或苹方。

将仓库克隆到 Codex 的个人技能目录。命令中的 `~` 代表用户主目录。

```sh
git clone https://github.com/wxh4355-oss/vlog-cut.git ~/.codex/skills/vlog-cut
cd ~/.codex/skills/vlog-cut
python -m venv .venv
```

Windows PowerShell 用 `.\.venv\Scripts\Activate.ps1` 激活环境，macOS 或 Linux 用 `source .venv/bin/activate`。然后运行

```sh
python -m pip install -r requirements.txt
python scripts/vlog.py doctor
```

确保 Codex 使用安装了这些依赖的解释器。可以用 `VLOG_PYTHON` 指定 PowerShell 启动器的解释器，用 `VLOG_FFMPEG`、`VLOG_FFPROBE` 指定程序位置，用 `VLOG_FONT_DIR` 和 `VLOG_INBOX` 指定字体和素材目录。可选安装 `av` 加速选镜图生成。

## 输出与调整

成片 `Vlog.mp4` 为 1920 × 1080、30 fps、H.264 和 48 kHz 双声道 AAC。工程内另有 `Preview.mp4`、两张 JPG 封面、中英文 SRT 和 `YouTube.txt`。仅在首次播放器超出片头预览范围时另存 `PlayerPreview.mp4`。

[剪辑方法](references/editing.md) 介绍如何安排叙事、高潮和留白。[时间线说明](references/sequence.md) 包含命令行用法、播放器位置、前景遮挡和逐拍剪辑示例。可以在 `story.json` 里调整后重新渲染。实际画面请检查 `work/QC-*.jpg` 和视频预览。

## 许可

本仓库仅包含技能、使用说明和 [MIT 许可证](LICENSE)。请自行提供可解码、可使用的视频、音乐、专辑封面和字体。使用 `"artwork": false` 可用实拍画面替代专辑封面。
