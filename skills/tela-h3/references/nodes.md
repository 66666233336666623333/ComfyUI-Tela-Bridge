# 在统一工作流中操作节点

先看用户要改哪一层。画布标题序号与图中 ID 不同。按节点类型和连接定位，表内 ID 只对应出厂 `Tela-H3.json`。默认图保存在 ComfyUI 的 `Tela Bridge/Tela-H3.json`，项目 API 导出为 `ComfyUI-Tela-Bridge/tools/Tela-H3.api.json`。

03 素材方式「逐段音视频接续」要求 01 选 Ref2VA，04 选 generate。每段的 video 和 audio 可一起使用，02 LoRA 与 05 放大设定仍由全片共用。切换规则和示例见 [逐段音视频接续](segments.md)。缺省的原生分窗仍保留原素材限制。

## 直接改用户正在看的 03 时间轴

主机和副机都能运行 Agent，默认访问本机 ComfyUI `http://127.0.0.1:8188`。主机可直接打开副机画布。副机的 Tela 端口 8765 仅用于推理，无需对外开放。节点挂载后会自动显示「Agent #编号」，无须复制任何凭据。点击状态按钮暂停，再点恢复。任何能访问副机 ComfyUI 端口的设备都可以用程序读写已连接的时间轴，包括收起的草稿。只在可信网络中使用，避免公网映射。

从技能目录运行，以下是只读命令。主机安装此技能后可用自己的 Python 3.10+，例如将 `$py` 设成 `'python'`。跨机器必须通过 `--url` 或 `TELA_COMFY_URL` 指定。素材路径始终相对副机的 ComfyUI/input。

```powershell
$py = 'python'
& $py -B -X utf8 scripts/timeline.py editors
& $py -B -X utf8 scripts/timeline.py read --live
& $py -B -X utf8 scripts/timeline.py files
```

- 只有一个时间轴可直接读写。多个时根据界面编号定位，给所有实时命令加同一个 `--editor 2`（2 仅为示例）。编号只用于选择连接。目标不清时先查画布和内容，不能猜第一个。没有连接时检查画布是否打开、是否暂停、首次升级后是否已刷新。`read` 不加 `--live` 读取磁盘版本，不能代替当前画布。
- 核对 `editor`、`node`、`revision`、`data.count`、`control_mode`、公共词、默认帧档和受影响的正文及素材。返回的 `data.scenes` 是数组，patch 的 `scenes` 是以字符串段号为键的对象。不要把当前显示的段落当成固定第 1 段。
- 按用户意图只改相关字段。例如第 2 段需要 124 帧、与前段重叠 39 帧，人物取当前段槽 3。下面假设已核实路径、前段可接受此重叠、当前为多参模式且已有两段。未列出的其他槽会保留。

```json
{
  "scenes": {
    "2": {
      "frames": 124,
      "overlap_frames": 39,
      "image_slots": {"3": "TelaBridge/dama_sheet_final.png"},
      "prompt": "<Subject 1> 的外观沿用 <Picture 3>。杯沿仍在唇下，她望向右侧，吸气后轻声回应，(S1) <d>[Chinese] 你还是来了。</d> 话音落下，杯子仍未放下。"
    }
  }
}
```

其他常用操作如下。

| 用户意图 | 要操作的字段与检查 |
|---|---|
| 改全片公共词 | 顶层 `common_prompt`，只改该字段。所有段都会受影响，逐段重查图号、对白与姿态 |
| 改段数或时长 | `count` 调启用数量，`segment_frames` 与 `overlap_frames` 设默认档。逐段 `frames`、`overlap_frames` 覆盖，null 恢复继承。新段补正文，检查隐藏草稿。整秒需求在排期后说明误差 |
| 删除中间一段 | 前端选中后点「删除本段」。通过 patch 时先读旧值，将后续完整段字段前移，补齐缺失项以清除目的段遗留值，再减 count。核对首段视频、重叠、引用和隐藏草稿。只减 count 会收起尾段 |
| 勾选、取消或清除单张图 | 例 `{"scenes":{"2":{"image_slots":{"3":false}}}}`，true 恢复已选文件，null 清空。同步移除失效图号。整组替换用 `images`，同一段不能同时传两者 |
| 选择视频、音频 | `scenes["1"].video` 在原生模式下只属于第一段，顶层 `audio` 属于整个任务，不能同时启用。逐段模式改用每段的 video 和 audio，禁用顶层音频。只填 input 下核实过的路径。核对 04 的 audio_mode |
| 切换首尾帧 | 核对 01 后设置 `control_mode=keyframes`，按段改 `first_frame / last_frame`。仅末图为图 1。FL2VA 不能接多参或独立音频，切回 Ref2VA 多参先核对旧图片槽和正文 |
| 修改接续与位置编码 | `window_blend` 可选 pin、average、warmup、auto，混合段长用 pin。`window_rope` 可选 local 或 global。保留现有选项，只有需求涉及才改 |

将最小 patch 保存为 UTF-8 的 `changes.json` 后，先核对本次排期和预检。可选的 `--cues cues.json` 应在 plan、check、apply 使用同一份。单画布示例中，发现多画布时将 `$target` 改为 `@('--live','--editor','2')`，并从 read 重新核对。

```powershell
$target = @('--live')
& $py -B -X utf8 scripts/timeline.py read @target
& $py -B -X utf8 scripts/timeline.py plan @target --patch changes.json
$checked = & $py -B -X utf8 scripts/timeline.py check @target --patch changes.json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $null -eq $checked.revision) { throw '时间轴预检失败' }
$checked.direction | ConvertTo-Json -Depth 12
```

只有用户要求写入后才运行下一步。先审核与 read 相比的改动、预检版本、警告和素材。若预检与最初读到的版本不同，重读合并。不要在未复核时自动取最新版本反复覆盖。

```powershell
& $py -B -X utf8 scripts/timeline.py apply --live --editor $checked.editor --revision $checked.revision --patch changes.json
```

客户端先验证当前版本并预检，写后回读同一编号。409 先看多画布或内容冲突，404 检查连接，403 检查网页跨站来源，400 核对参数，504 先读回确认。修改后确认预期字段和未改段。写回只作用于当前画布，不会保存或排队，用户要求持久化时再保存画布。

## 其他节点怎么操作

以下设置通过前端节点控件或用户要求操作的完整 API 图修改。时间轴 `/live` 仅能读写 03，不能靠改时间轴伪装成已切换模型或 LoRA。涉及当前图其他节点时，先读实际 UI 或当前图的 API 导出，保留原连线和自定义值。需要可选项可读 ComfyUI 的 `GET /object_info/<节点类型>`，不要拼造模型名。API 图中的输入用 `inputs` 名称访问，不把 UI 序号当作字段下标。

| 画布 / ID | 实际节点与操作 |
|---|---|
| 01 / 2 | `TelaBridgeConfigure` 核对 `server_url`、`model`、`remote_model` 和 `timeout_s`。远端模型覆盖值非空时检查实际模型。选择 Ref2VA 多参或 FL2VA 首尾帧，保留连到 03 的 model_info |
| 02 / 3 | `TelaBridgeLoRAStack` 每槽是 `enabled_N / name_N / weight_N`。本图 4 槽，保留用户风格槽。默认首槽配 Ref2V Turbo 8 步或 FL2V Turbo 4 步，权重 1。切模型后核对真实首槽和 04，不假定 API 会自动联动 |
| 03 / 19 | `TelaBridgeTimeline` 用上述流程。无头 API 提交时只将预检的 data 序列化成 `timeline_data`，保留 model_info。预览 14 看实际排期，20 看各段启用素材 |
| 04 / 4 | `TelaBridgeStoryGenerate` 在 `resolution` 选已有比例档，核对 `seed / steps / cfg / sampler / audio_mode`。出厂 Turbo 配 lcm、CFG 1，FL2VA 用 generate。输入接 02 的 server 和 03 的 story |
| 05 / 5 | `TelaBridgeUpscale` 用 `use_3d` 切换，分别核对 `model_3d / model_2d`、`scale` 和分块设置。保持一采 latent 直连，实际尺寸看预览 16 |
| 06 / 6 | `TelaBridgeRefine` 保留 05 的 samples 和 04 的 context。单独改 `seed / steps / cfg / sampler / denoise`，出厂为 3 步、CFG 1、euler、denoise 0.25。不要把一采加速参数直接复制过来 |
| 07–08 / 7、8 | `VAELoader` 选 H3 视频 VAE，`VAEDecode` 解码精修结果。段间不插入视频编解码 |
| 09–10 / 9、10 | `CreateVideo` 用最终图像与 04 的音频，24 fps。`SaveVideo` 核对 `filename_prefix` 和格式。仅在用户要求出片时提交并检查实际输出 |

具体参数影响见工程内 `ComfyUI-Tela-Bridge/web/Tela-H3.html`。外部 LLM 提示词增强是独立功能，其服务商的密钥设置不参与 Agent 直连。
