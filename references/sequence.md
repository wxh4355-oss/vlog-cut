# 时间线格式

## 为每一期创建独立工程

在仓库目录下执行，或将脚本路径换成安装目录中的绝对路径。输入可以混放在同一个目录，也可以传入多个文件夹和单独曲目。省略输入时默认取当前工作目录下的 `VlogInbox`，可用环境变量 `VLOG_INBOX` 修改。

```sh
python scripts/vlog.py prepare VlogInbox --out VlogOutput-01
python scripts/vlog.py listen VlogOutput-01 M01 0 12
python scripts/vlog.py plan VlogOutput-01
python scripts/vlog.py render VlogOutput-01
```

- 每个输入路径单独传参。不要把参考样片、旧成片或整个音乐库混入原片。选择一个空的输出目录，用户已有的项目另存版本。安装、字体和环境变量见 [README](../README.md)。
- 通过 `work/review` 查看缩略图，试听 `listen` 生成的原声音频片段。在渲染前修改 `story.json`。未能读取的输入会写到 `media.json` 的 `skipped`，用户指定的歌曲若无法使用要明确说明。
- `media.json` 的 `videos` 按拍摄时间排序。`samples[].t` 是文件内秒数。`music` 记录 `bpm, phase, confidence, beats, hits, drops`，前三项分别是速度、相位和置信度。beats、hits、drops 是原曲秒数，drops 按能量变化排序。用 ID 引用当期文件，别依赖旧编号。


## 从第一声音乐开始

下例假设已扫描出 `V001`、`V002` 和 `M01`，原片时长充足。先听一秒现场声，接着音乐从原曲第 24 秒开始。按 120 BPM 计算，播放器出现在成片第 30 帧，停留 5 秒。第 7 秒换镜，播放器没有占用额外时间。

```json
{
  "title": "等到日落",
  "english": "THE LAST LIGHT",
  "sequence": [
    {"video": "V001", "src": 0, "seconds": 1},
    {"music": "M01", "src": 24, "bpm": 120,
      "player": {
        "dur": 5, "anchor": [0.5, 0.57], "follow": 0.35,
        "quad": [[0.4, 0.32], [0.6, 0.32], [0.73, 0.91], [0.27, 0.91]]
      }},
    {"video": "V001", "src": 1, "beats": 12, "label": "walk"},
    {"video": "V002", "src": 2, "beats": 8, "grade": "dusk", "label": "sunset"}
  ],
  "captions": [{"at": "sunset", "dur": 2.5, "zh": "赶上了。", "en": "Just in time."}],
  "chapters": [{"at": 0, "title": "出发"}],
  "description": "天黑之前，走到海边。"
}
```

## 调整音乐播放器

顶层 `player` 设置全片默认值，音乐行中的同名字段可以覆盖它。默认开启。每个音乐 ID 在首次使用时显示一次，跳到同一首歌的副歌不会再次触发。用 `"player": false` 关闭，或在单条音乐行内用 `"player": {"repeat": true}` 让它再次出现。完全没有配乐时不显示。

| 字段 | 设置方法 |
| --- | --- |
| `dur` | 默认按双拍取约 4–6 秒，可指定秒数。遇到章卡、断乐、换歌或曲尾会提前结束。音乐在章卡中开始时延至实拍，进度仍跟随歌曲 |
| `title`、`artist` | 默认读本地标签，缺失时解析“歌手 - 歌名”格式的文件名。可手动更正，另核对发布署名 `credits` |
| `artwork`、`opacity` | 默认读取内嵌封面。没有封面或设为 false 时用首镜画面。透明度系数默认 1，范围 0–1.2 |
| `x`、`top`、`bottom`、`width` | 默认中心横坐标 0.5、顶边 0.115、底边 0.84、底宽 0.395。`perspective` 是顶宽与底宽之比，默认 0.51 |
| `quad` | 覆盖自动梯形。四点从左上顺时针写到左下，使用可见成片的相对坐标，每对坐标均为横向、纵向各 0–1 |
| `anchor`、`follow` | 指定第一帧的跟踪点与跟随强度。默认 0.58，取 0 锁定画面，取 1 完整跟随估计运动。跟踪平移、旋转和缩放，切镜重新定位 |
| `foreground` | 至少三对坐标围成的前景遮挡多边形，仅作用于出现时的第一个镜头，随锚点移动。需按实际轮廓设置，不会自动分割人物 |

例如车篮挡住面板下方时，可在该曲的 `player` 对象里加入 `"foreground": [[0.44,0.77],[0.56,0.77],[0.58,1],[0.42,1]]`，再逐帧检查边缘。`timeline.json` 的 `players` 列出每次显示的帧区间、原曲入点和时长。

## 编排镜头和声音

- 顶层 `cover_index` 是所有实拍镜头中从 0 开始的序号，含预告镜头，不含章卡或音乐行。选择脸部清晰或主题突出的画面。`cover_title` 可用换行固定两行。若曲名与文件名不同，顶层 `credits` 用曲目 ID 映射到正确署名。
- `sequence` 依次播放。音乐行不占时长，`src` 指原曲入点，缺省用分析的相位。音乐播到下一音乐行或片尾。可多次用同一首的不同入点。若从非拍点起歌，先用 `until` 对齐首个动作。可覆写 `bpm`，用 `gain` 调 dB、`fade_in` 和 `fade_out` 调秒数。原曲太短会提示空白区，可选另一段续接。用 `{"music":null}` 断乐留环境声，此段建议按秒切。
- 画面行选择 `card` 或 `video`。直接用实拍开场，章卡支持 orange、blue、end。每行时长只用一种单位，`beats` 为拍数可带小数，`seconds` 为秒数，`until` 为当前音乐文件内的绝对结束秒数。`snap:true` 将本行结束吸附到 65 毫秒内最近的瞬态，下一落点仍按原乐句计算。每个音乐行重新建立时间基准。用 `label` 唯一命名行首。
- `video` 的 `src` 是视频文件内的秒数。消耗时长为成片时长乘 `speed`，给末尾留几帧。画面可选 `grade` 为 day、dusk、night、blue 或 none，`light` 建议从 ±0.02 开始。`fit` 默认横片 crop、窄幅 contain。crop 可调 `zoom` 及 `x,y`，0 到 1 表示裁剪框从左到右、从上到下的相对位置。`fx` 加在进入本镜的切点上，可填 cut、wipe、bands、shutter。
- `ambience` 调整本镜自然速度原声的相对分贝，−99 静音。变速超过 5% 默认静音。为原声特写、声桥或关键对白设置 `voices`。音桥独立用原速播放，可选 `gain, duck, fade_in, fade_out`，同步对白保留画面原速并静音重复的环境轨。
- `captions, voices, chapters` 的 `at` 写标签或绝对成片秒数，`offset` 可正可负，`dur` 用秒。字幕按时间自动排序，不能重叠或盖章卡。普通字幕默认 sub，地点时间用 loc。章卡自动加入 SRT。结合实际成片写发布简介和章标题，章节从 0 起，按有意义的段落划分。
- 出行主题可在 captions 使用 `{"kind":"route","at":"leave","dur":3.6,"stops":[["起点","START"],["终点","FINISH"]]}`。填 2–6 个可证实的中英文地点，生成路线进度条和对应的双语字幕。未核实的路线不要画。
- `plan` 计算到 30fps 的绝对帧。查看 `events[].frame` 对齐点及 `song_time`。修正错位、越界、曲尾不足和未用曲目。按项目时长预留磁盘空间。渲染自动复用相同的镜头缓存，硬编失败时用 `render $out --cpu --jobs 2`。检查记录在 work/check.log，重剪前保存原发布版本，修改 story 后重新 render。
