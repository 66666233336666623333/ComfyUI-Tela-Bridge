# ComfyUI-Tela-Bridge

**用 [Tela](https://github.com/sfumato-ai/tela) 常驻推理加快 MiniMax H3 生成，在 ComfyUI 里用一个时间轴节点编排整条多参长视频。** 从两段扩展到七段，画布连线保持不变。每段可以换提示词和参考素材，整片还能在潜空间放大后二次采样。

[English](README.en.md) · [长视频演示](#两次长镜头实验) · [Windows 安装](docs/WINDOWS.md) · [统一工作流](workflows/Tela-H3.json) · [节点手册](web/Tela-H3.html) · [Agent 使用指南](skills/tela-h3/SKILL.md) · [实验报告](docs/EXPERIMENTS.zh-CN.md) · [长篇研究记录](docs/RESEARCH.zh-CN.md)

| 核心能力 | 在工作流里怎么用 |
|---|---|
| **Tela 常驻推理** | 让后台服务连续处理首采与精修。兼容请求复用引擎和 DiT 权重，省去重复加载的开销。Tela 保留原生 NVFP4 量化、注意力和 CUDA 内核 |
| **一个节点管理整条时间轴** | 在 03 里增删、复制或调整段落顺序，按帧数和秒数选段长与重叠。节点自动算出每段新增时长和成片总长，无需为每段复制节点或重新接线 |
| **逐段多参，连续生成** | 在 Ref2VA 独立接续模式下，每段可直接勾选最多 9 张图、1 路视频和 1 路音频。公共词只写一次，各段另写动作与声音。后段承接前段末尾的音视频潜变量 |
| **潜空间放大与二采** | 05 一键切换 2D / 3D 放大器，06 单独设步数和去噪强度。两阶段直传 H3 原生 LATENT，保留首采音频，中间不经过 MP4 或视频 VAE 编解码，最终只解码一次 |

**实测**　[76 秒长镜头](docs/EXPERIMENTS.zh-CN.md)用同一个时间轴节点编排 7 窗，6 处音视频重叠区均通过精确校验。另一次 [8 秒两阶段测试](research/control/jobs.json)从 640×640 放大到 800×800，2 次首采和 2 次精修共用 1 个引擎，权重加载计数始终为 1。尚无同条件的原生 ComfyUI 耗时对照。

**开始使用**　先按 [Windows 指南](docs/WINDOWS.md)编译带补丁的 Tela v0.5.1，再导入[统一工作流](workflows/Tela-H3.json)。原版服务缺少扩展接口。请自备模型和素材。实测环境为 Windows x64 和 RTX 5090 D 32 GB。

## 工作流

**单节点指分段编排。** 03 集中了段数、时长、重叠、提示词和素材选择。模型、LoRA、生成、放大、精修及输出仍各自独立，方便单独调参或更换。

```mermaid
flowchart LR
    A["01 模型 → 02 LoRA"] --> D["04 Tela 生成"]
    B["03 分段时间轴"] --> D
    D -->|视频 LATENT| E["05 放大"]
    D -->|逐段上下文| F["06 Tela 精修"]
    E --> F
    F --> G["07、08 视频 VAE"]
    G --> H["09、10 合成和保存"]
    D -->|原始 AUDIO| H
```

## 先跑通 8 秒

1. 按[构建与配置说明](docs/WINDOWS.md)准备独立的 Tela 源码目录，校验并应用补丁，编译服务，配置权重。在 ComfyUI 另装 [LBH 原版 H3 放大器](https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler)，将 Bridge 接入 `custom_nodes`。
2. 从本仓库目录执行下面的命令。使用安装了 ComfyUI 依赖的 Python。服务已有实例时跳过启动步骤。

```powershell
.\Start-Tela.ps1
Invoke-RestMethod http://127.0.0.1:8765/h3/status
python tools/prepare_example.py quick --out quick.json
```

3. 检查 `ready=true`、`abi_version=4`、`latent_protocol=1`、`av_prefix=1`，重启或刷新已加载插件的 ComfyUI。拖入 `quick.json`，核对 01、02、05、07 的模型，再点运行。这个例子无需参考素材，首采 832×480，放大 1.25 倍。两个 107 帧片段共享 22 帧，合计 192 帧，24 fps 下正好 8 秒。

[出厂图](workflows/Tela-H3.json)保留咖啡馆示范和画布布线，请替换或准备两个示范图片槽和储存的首尾帧。日常只需维护这一张图。可用同一工具把 `quick` 换成 `four`，得到保留四段实用设置的[脱敏示例](examples/four-scene.timeline.json)，4 × 209 − 3 × 73 = 617 帧。`glass32` 和 `hospital76` 用于复查实验排期，需要自备与时间轴匹配的素材，跳过放大和精修。加 `--api` 可生成 [ComfyUI API 格式](tools/Tela-H3.api.json)。工具只写新文件，不会排队。

## 节点怎么协作

| 画布 | 用途和建议起点 |
|---|---|
| 01 模型选择 | 设定 Tela 地址、模型、单次请求超时。`remote_model` 非空时优先。模型信息输出连接 03，切换时同步约束素材类型 |
| 02 LoRA 堆叠 | 每个节点四槽，按顺序串到 16 项。先用匹配模型的 Turbo，权重 1。切换 Ref2VA / FL2VA 要同时核对 LoRA 和步数 |
| 03 时间轴 | 每段选取并勾选图片、视频、音频或首尾帧。可增删、复制、调序、预览净增时长。设置面板可编辑增强指令，选本地 TextGenerateV2 或外部 Chat Completions。外部服务会收到提示词 |
| 04 生成 | 选择分辨率档位、种子、步数、CFG、采样器和声音模式。返回标准 LATENT、AUDIO、精修上下文、音频潜变量及可用时的正向条件。Ref2VA Turbo 示例用 LCM 8 步、CFG 1 |
| 05 潜空间放大 | 一个开关调用原版 2D 或 3D 节点，原插件无需修改。按模型选择对应分支。长片从 1.25 倍起，检查实际对齐尺寸 |
| 06 精修 | 同时连接 05 的视频与 04 的上下文。可独立指定采样、去噪、Sigma 和 LoRA。先试 Euler 3 步、CFG 1、去噪 0.25。独立接续按段复用条件 |
| 07–10 输出 | VAELoader 选择 H3 视频 VAE，VAEDecode 解码最终潜变量。CreateVideo 接 04 的声音和解码图像，保持 24 fps。SaveVideo 决定格式和保存位置 |

另有 `TelaBridgeCheck` 查询运行状态，`TelaBridgeFree` 在空闲时释放资源，`TelaBridgePromptOutput` 接收本地增强文本。默认画布共 13 个节点，含 3 个预览。参数、连线、缓存和失败处理详见[离线手册](web/Tela-H3.html)与[实现记录第 3 节](docs/RESEARCH.zh-CN.md)。下载仓库后用浏览器打开 HTML 可搜索。

## 如何写分段和选参考

- **公共词**只写始终成立的条件，例如“阴天的窗边，人物穿灰色针织衫，镜头保持在桌子南侧”。**分段词**写本段看得见的动作、姿态和声音。例如第一段“她抬起空杯，到唇边停住”，第二段“空杯已在唇边。她向杯底看了一眼，放回杯垫”。模型不会从全文自动分配句子。重叠区交代已有状态，新动作放在净增区。
- **原生 Ref2VA 分窗**由 Tela 调度，视频引导限首窗，与全局独立音频互斥。**逐段 Ref2VA 接续**用 `independent / pin / local / generate`，每段可同时用最多 9 张图片、1 路视频、1 路音频，关闭全局音频。参考音视频为 2–15 秒，视频还要适配本段。**FL2VA** 支持逐段首图、尾图、双图或留空，禁用多参。Ref2VA 关键帧路径仍属实验功能。
- 当前 Bridge 在 24 fps 下提供 `17n+5` 的 107–345 帧档位，重叠从 22 帧起、步进 17，须小于相邻两段。总帧数等于各段帧数之和减去各交界重叠。上限为 2,878 帧和 168 个窗。带外部前缀的一段须能放进一个物理窗，显存可能先到上限。

## 具体改了 Tela 什么

基于 [v0.5.1 / 63118a0](https://github.com/sfumato-ai/tela/tree/63118a0963d7bd734fa6f07fce010bf032485e5b)，合并 14 次开发提交、19 个文件的改动。可对照[补丁](tela/bridge-v0.5.1.patch)、[变更清单](tela/changes.txt)和[校验值](tela/manifest.json)。

1. 在原有串行服务和任务队列增加 `/h3/status`、`/h3/generate`、`/h3/refine`、`/h3/request`、`/h3/free`，支持 multipart 张量上传、任务查询、取消和清理。公开 C ABI 保持原样。服务可复用引擎，切换模型或显存压力仍可能引起重载或卸载。
2. H3 管线接收和返回原生潜变量及条件，支持完整打包请求回放。按通道拷贝上一窗的音视频尾部，把共享位置设为固定区，并用原生噪声缩放重建采样输入。精修冻结音频，按高分辨率重建视频前缀。阶段间没有 MP4 或视频 VAE 往返，参考素材仍需正常读取和编码。
3. 分窗增加显式位置、分段正文和参考图组，Qwen 与 DiT 使用一致的选图，记录关键帧落点。调整分窗缓冲区、校验 LoRA 和声音输入，并修正 MSVC 下的 CuTe 模板兼容性。保留原有量化、注意力和 CUDA 计算实现。

## Agent 与主副机

将 [skills/tela-h3](skills/tela-h3) 整个目录安装到 Agent 的技能目录。包含[剧本交接规范](skills/tela-h3/references/drama-handoff.md)、[逐节点操作](skills/tela-h3/references/nodes.md)、分镜时间表和脚本。`TELA_COMFY_URL` 指向副机的 ComfyUI，Tela 可以仅监听副机本地 8765。直连时间轴 API **没有身份认证**，限制在可信网络，避免公网端口映射。

```powershell
python skills/tela-h3/scripts/timeline.py editors
python skills/tela-h3/scripts/timeline.py read --live
python skills/tela-h3/scripts/timeline.py plan --live --patch skills/tela-h3/references/multi.json
```

用 `files` 查素材，`plan` 看时间，`check` 校验实际文件。`apply` 需要当前版本号及在线编辑器，写回后重读。它只编辑时间轴，保存画布和提交推理是独立操作。

## 两次长镜头实验

| A · 黄仁勋 · 32 秒 · 4 窗 | B · 唐纳德·特朗普 · 76 秒 · 7 窗 |
|:---|:---|
| [![玻璃碎裂后人物重新入镜，三路画面对照](research/glass32/preview.jpg)](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-glass32-zh-en.mp4) | [![医院近景中的面孔与双语字幕对照](research/hospital76/preview.jpg)](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-hospital76-zh-en.mp4) |
| [下载视频](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-glass32-zh-en.mp4) · [双语解说 SRT](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-glass32-zh-en.srt) | [下载视频](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-hospital76-zh-en.mp4) · [双语解说 SRT](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-hospital76-zh-en.srt) |
| 人物被玻璃碎片遮挡后，目标面孔能否延续？ | 人物转身时看脸与字幕，结尾看红色数字出现的先后。 |

### 三个画面分别是怎么做的？

**看 Bridge 的生成效果，请看右上 02。** 左上 01 是两种方法共同的参考。右上 02 和左下 03 分别从这段素材出发，互不串联。

| 视频位置与标号 | 画面如何产生 | 对照时看什么 |
|---|---|---|
| **左上 01 · 参考片段** | 从剪辑中取出这一镜，按时间对齐并缩放展示，未做 AI 人脸编辑 | 先确认原演员的姿态、镜头运动、配角位置、字幕和数字的出现时机 |
| **右上 02 · Tela H3 首采** | ComfyUI 把每窗视频、提示词和该窗启用的肖像图交给 **MiniMax H3 Ref2VA**。后窗锁定前窗尾部的音视频潜变量，其余区域由模型整幅重绘。04 生成直接接 08 解码，跳过 05 放大和 06 精修 | 即使要求只换脸，头发、衣服、路人、背景与文字也可能一起改变。两次实验的 9 处接续检查都针对这一路 |
| **左下 03 · 独立局部换脸** | 在参考帧上用 **SCRFD** 定位人脸，**ArcFace** 提取目标肖像特征，**InSwapper 128** 生成人脸，再用蒙版贴回原镜头。由独立的离线脚本完成，未调用 Tela | 镜头和字幕来自参考画面。实验 B 的字幕区域逐像素一致只在这一路的无损母版上验证。Bridge 工作流不包含这套换脸脚本 |

**右下是读数和解说。** 分窗条和重叠帧数属于右上 02，进入各窗新增画面时切换。两条对照视频各自从第 0 帧计时，整屏共用参考片段的声音。画面编号与工作流节点编号彼此独立。

**建议暂停对照**　实验 A 片内第 25 秒看人物重新入镜后的面部轮廓。实验 B 第 31 秒比较三处画面下缘，右上漏掉了含 5,137 的一行字幕。第 70 秒再看红色数字，右上已经出现，左上尚未出现。

[全部附件和校验值](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/tag/experiments-2026-12-09) · [逐路方法与测量结果](docs/EXPERIMENTS.zh-CN.md) · [实现与局限](docs/RESEARCH.zh-CN.md)

**参考剪辑**　[《流浪地球2》经典长镜头，全程高能合集！](https://www.bilibili.com/video/BV1FV411V7Tt/)，由 [w空丶](https://space.bilibili.com/570144366/) 于 2023 年 8 月 7 日发布在哔哩哔哩。两条实验的参考画面与音轨均取自该合集。 [素材与转载说明](THIRD_PARTY_NOTICES.md)

## 实验与验证

[两次实测](docs/EXPERIMENTS.zh-CN.md)的 9 处音视频前缀全部通过精确比较。32 秒实验中目标面孔没有稳定保持。76 秒实验中后段近景较好，但红色数字提前 111 帧，即 4.625 秒。2,280 帧字幕保护区逐像素一致来自另做的局部合成。Bridge 本身没有换脸或字幕保护器。两次影片测试直接解码首采。[独立的两阶段对照](research/control)覆盖了放大、精修、权重复用和中间解码计数。

运行 `python -B -m unittest discover -s tests -v`。发布环境带可选 Mie 对照时 87 项通过，缺少该对照时 86 项通过、1 项跳过。原生定向测试 2 项通过、2 项因缺少外部数据跳过。新机器完整编译和极限长度压力测试仍待验证。[长期研究记录](docs/RESEARCH.zh-CN.md)给出了音频取整、逐段参考、失败样本和后续复现实验。

## 许可

独立编写的 Bridge 节点、工作流、工具、Agent 指令与原创文档采用 [MIT](LICENSE)，允许修改、再分发和商用，保留版权与许可声明。Tela 补丁和修改后的 Tela 仍受 [Sfumato 原许可](tela/LICENSE) 约束，其商业许可条件另计。请同时阅读[第三方声明与致谢](THIRD_PARTY_NOTICES.md)。模型和素材须另行取得相应权利。
