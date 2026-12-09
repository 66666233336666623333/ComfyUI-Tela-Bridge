# 时间轴 patch 和素材槽

排期、对白与动作分配见 [导演与时间边界](direction.md)。以下仅列写入节点的字段。公共与正文合并后每段最多 65536 UTF-8 字节，逻辑段合计和展开为推理窗后均不得超过 1 MiB。公共词按实际使用次数计入。

## 逐段音视频接续与原生模式的区别

要给每段各自的参考视频和声音，用下方字段覆盖现有时间轴。在非空素材槽前先读取旧值。示例文件名需替换为真实 input 路径，保留用户需要的其他图片槽。

```json
{
  "continuation":"independent","control_mode":"references","audio":null,
  "window_blend":"pin","window_rope":"local","count":2,"segment_frames":107,"overlap_frames":22,
  "scenes":{
    "1":{"video":"a.mkv","audio":"a.wav","prompt":"按 <Video 1> 向右移动，伴随 <Audio 1> 的低音，逐渐减速。"},
    "2":{"video":"b.mkv","audio":"b.wav","prompt":"承接向右滑行的姿态，减速后按 <Video 1> 向左滚动，音高转为 <Audio 1> 的高音。"}
  }
}
```

逐段模式下，单段最多 9 图、1 视频和 1 音频。视频仅取画面，音频需独立选择，允许两者并用。视频不得超过本段，视频与音频各为 2–15 秒。素材按本段局部时间准备，包含重叠。后段从首采即锁定上一段音视频尾部，精修锁住高分辨率视频前缀，最终保留首采声音。仅 Ref2VA 和 generate。单段无法在显存内执行时降低分辨率或缩短段长。切回 native 前请清除后段 video 与每段 audio，并按需恢复全局音频。

## 模式与字段

- `media_mode` 保持 files，`control_mode` 为 references 或 keyframes。patch 中 scenes 是以字符串段号为键的对象，完整 data 中 scenes 是数组。段落的 frames / overlap_frames 为 null 时继承默认值。最外层是 segment_frames、overlap_frames、count、window_blend、window_rope、common_prompt、audio、control_mode、continuation。不要传秒数字段。
- Ref2VA 的每段 images 为 0–9 个图片槽。路径相对 ComfyUI/input，使用正斜杠。路径字符串即启用，null 清空，{"path":"...","enabled":false} 暂停使用。段内同一路径不能重复，跨段可复用。图像使用静态 PNG、JPEG、WebP 或 BMP。
- 一个段内占槽 3、7 时写 `<Picture 3>` 和 `<Picture 7>`，按启用槽升序，Bridge 会转换成窗内图 1、图 2。不要自己压号。下一段从自己的槽重新解释。素材与角色分开编号，`<Subject 1>` 是正文中定义的角色，不会选中图片。公共提示词若含图号，每段都要启用同槽且语义一致。图片槽没有自动继承。
- 修改已有槽的 patch 如 `{"scenes":{"2":{"image_slots":{"3":false,"7":"TelaBridge/cara-face.png"}}}}`。true 只重新启用一个非空槽。修改时检查同段是否仍有旧标签。不能同时传 image_slots 和 images。未启用的文件仍可能保存在工作流里，分享前清空不想外传的路径和收起的草稿。
- 仅原生多参模式（continuation 缺省或 native）的视频只允许第 1 段的 video 字段，一路，2–15 秒，折算后不得超过首窗，写 `<Video 1>`。只取画面，须明确是借动作、构图还是镜头轨迹。后续段禁止传 video 文件或引用它，公共词中不能放跨段视频标签。全片独立音频用顶层 audio，2–15 秒，与首段启用视频互斥。只有启用时才可引用 `<Audio 1>`。generate 让模型生成声音，forced 需要音频并在成片端按长度裁补。首段视频不能提供原声。总请求 512 MiB 还包含二采张量，不能把全部额度留给文件。
- FL2VA 一律 keyframes、audio_mode=generate。每段 first_frame、last_frame 可分别用路径、启用对象或 null。仅尾帧启用时它是 `<Picture 1>`，两张时按首、尾为 1、2。没有图片就不写图片标签。普通多参槽在此模式下不发送。只控制全片首尾就只设第一段首图和最后一段尾图。相邻两段首尾在重叠内可能分属两个时刻，不能把它们当作同一帧。引用图片只提供引导。

## 可运行示例

[两段自然语言多参](multi.json) 演示跨段换槽。[三段短剧](drama.json) 演示在每个正文框内写六个分区，[事件表](drama-cues.json) 单独作为 --cues 参数传入。[首尾帧](frames.json) 演示首段只给起点、末段只给终点。示例针对出厂模板，使用前确认 input 中的文件名。用在已有工程时检查保留的隐藏槽和覆盖值，不要直接覆盖用户素材。
