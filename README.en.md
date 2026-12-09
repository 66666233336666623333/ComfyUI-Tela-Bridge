# ComfyUI-Tela-Bridge

**Use [Tela](https://github.com/sfumato-ai/tela) for fast, resident MiniMax H3 inference and direct a long video from one timeline node in ComfyUI.** Go from two scenes to seven without rewiring the graph. Change prompts and references per scene, then optionally upscale the video latent and run a second sampling pass.

[中文](README.md) · [Video comparisons](#two-long-shot-experiments) · [Windows setup](docs/WINDOWS.md) · [Workflow](workflows/Tela-H3.json) · [Node manual (Chinese)](web/Tela-H3.html) · [Agent guide (Chinese)](skills/tela-h3/SKILL.md) · [Experiments](docs/EXPERIMENTS.zh-CN.md) · [Research notes](docs/RESEARCH.zh-CN.md)

| Capability | How it works |
|---|---|
| **Resident Tela inference** | A background server handles generation and refinement. Compatible requests reuse the engine and DiT weights to avoid repeated loads. Tela retains its native NVFP4 quantization, attention and CUDA kernels |
| **One timeline node for the entire sequence** | Add, duplicate, delete or reorder scenes in 03. Choose scene lengths and overlaps in frames and seconds. The node calculates the new duration of each scene and the total runtime without duplicating nodes or adding wires |
| **Per-scene references and continuity** | In independent Ref2VA mode, select up to nine images, one video and one audio guide per scene. Write the common prompt once and direct each scene separately. Each new window inherits the previous audio and video latent tails |
| **Latent upscale and a second pass** | Switch between 2D and 3D in 05. Set refinement steps and denoise independently in 06. Native H3 latents pass between stages without an MP4 or video VAE round trip. Decode video once at the end and keep first-pass audio |

**Measured results** — One timeline node scheduled seven windows for a [76-second shot](docs/EXPERIMENTS.zh-CN.md). All six audio and video overlaps matched exactly. In a separate [eight-second two-stage test](research/control/jobs.json), two generation and two refinement requests shared one engine as the workflow went from 640×640 to 800×800. The weight-load counter stayed at one. A matched speed comparison with native ComfyUI is still open.

**Get started** — Follow the [Windows guide](docs/WINDOWS.md) to build patched Tela v0.5.1, then import the [unified workflow](workflows/Tela-H3.json). Stock Tela lacks the extended endpoints. Supply your own weights and media. Testing used Windows x64 and an RTX 5090 D 32 GB.

## Workflow

**One node handles scene planning.** Node 03 owns the scene count, timing, overlaps, prompts and media selection. The model, LoRA stack, generation, upscale, refinement and output nodes stay separate so you can tune or replace them independently.

```mermaid
flowchart LR
    A["01 Model → 02 LoRAs"] --> D["04 Generate in Tela"]
    B["03 Scene timeline"] --> D
    D -->|video LATENT| E["05 Upscale"]
    D -->|scene context| F["06 Refine in Tela"]
    E --> F
    F --> G["07–08 Video VAE"]
    G --> H["09–10 Create and save video"]
    D -->|first-pass AUDIO| H
```

## Run an eight-second check

1. Follow the [build instructions](docs/WINDOWS.md) to prepare a separate Tela checkout, check and apply the patch, build the service and place the weights. Install the [original LBH H3 upscaler](https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler) separately. Link this repository into ComfyUI's `custom_nodes`.
2. In the Bridge directory, use the Python environment that runs ComfyUI. Skip the first command if the patched server is already running.

```powershell
.\Start-Tela.ps1
Invoke-RestMethod http://127.0.0.1:8765/h3/status
python tools/prepare_example.py quick --out quick.json
```

3. Check for `ready=true`, `abi_version=4`, `latent_protocol=1` and `av_prefix=1`. Restart ComfyUI after adding the nodes and refresh the browser. Drop in `quick.json`, confirm the models in 01, 02, 05 and 07, then queue it. This text-only example uses 832×480 and a 1.25× upscale. Two 107-frame scenes share 22 frames, giving 192 frames at 24 fps.

The [factory workflow](workflows/Tela-H3.json) retains the café demonstration. Replace the two example images and the stored frame anchors, or supply the files listed in the guide. The same graph supports different scene counts. Replace `quick` with `four` to build a [sanitized four-scene preset](examples/four-scene.timeline.json) with 4 × 209 − 3 × 73 = 617 frames. The `glass32` and `hospital76` presets reproduce the experimental schedules, bypass upscale and refine, and require your own matching assets. Add `--api` for [ComfyUI API format](tools/Tela-H3.api.json). The tool only writes new files and never queues work.

## What the nodes do

| Canvas | Controls and starting points |
|---|---|
| 01 Configure | Set the Tela URL, checkpoint and per-request timeout. A nonempty `remote_model` overrides the selector. Connect its model information output to 03 to enforce model-specific media rules |
| 02 LoRA stack | Four slots per node, up to 16 ordered entries across a chain. Start with the matching Turbo LoRA at 1.0. Check the family and step count when switching between Ref2VA and FL2VA |
| 03 Timeline | Add, delete, copy and reorder scenes. Choose files, enable the intended slots and inspect the net duration. Edit the enhancement instruction in settings. Use local TextGenerateV2 or an external Chat Completions service. The latter receives prompt text |
| 04 Generate | Choose resolution, seed, steps, CFG, sampler and audio mode. Outputs video LATENT, AUDIO, refinement context, audio latent and positive conditioning where available. The Ref2VA Turbo example uses LCM, 8 steps and CFG 1 |
| 05 Latent upscale | One switch dispatches to the original 2D or 3D node without editing that plugin. Select the corresponding weights. For long clips start at 1.25× and check the aligned size |
| 06 Refine | Feed the upscaled samples from 05 and context from 04. Set sampling, denoise, optional sigmas and LoRAs independently. Try Euler, 3 steps, CFG 1 and denoise 0.25. Independent continuation uses per-scene conditioning |
| 07–10 Output | VAELoader selects the H3 video VAE. VAEDecode turns the final latent into frames. CreateVideo pairs them with 04 audio at 24 fps. SaveVideo controls the container, encoding and path |

`TelaBridgeCheck` inspects the service. `TelaBridgeFree` releases resources when idle. `TelaBridgePromptOutput` collects text from local enhancement. The factory canvas has 13 nodes, including three previews. Open the [searchable HTML manual](web/Tela-H3.html) locally or see [section 3 of the research notes](docs/RESEARCH.zh-CN.md) for ports, caching and failure handling.

## Scene boundaries and references

- Put persistent facts in the **common prompt**, for example “Overcast window light, grey sweater, camera on the south side of the table.” Write the action and sound into each **scene prompt**. Scene 1 could end with “She raises an empty cup and pauses at her lips.” Scene 2 starts with “The cup is already at her lips. She looks inside and returns it to the saucer.” The model receives the common text and the current scene, with no automatic script segmentation. Describe the inherited state in the overlap and introduce new action in the new frames.
- **Native Ref2VA windows** use Tela's scheduler. Video guidance is limited to the first window and excludes a separate global audio guide. **Independent Ref2VA continuation** uses `independent / pin / local / generate` with global audio guidance off. Enable up to nine images, one video and one audio reference per scene. Audio and video guides must be 2–15 seconds long. The video must also fit its scene. **FL2VA** supports text alone or first and/or last frames per scene. Multi-reference inputs are disabled. Ref2VA frame anchors are experimental.
- At 24 fps, the Bridge offers `17n+5` lengths from 107 to 345 frames. Overlaps begin at 22 frames, increase by 17 and must be shorter than both neighbors. Subtract each overlap once from the sum of full scene lengths. The planner caps output at 2,878 frames and 168 windows. A scene with an external prefix has to fit one physical window. Available VRAM may impose a lower limit.

## Changes to Tela

The [patch](tela/bridge-v0.5.1.patch) combines 14 development commits across 19 files against [v0.5.1 / 63118a0](https://github.com/sfumato-ai/tela/tree/63118a0963d7bd734fa6f07fce010bf032485e5b). See the [change log](tela/changes.txt) and [source and patch hashes](tela/manifest.json).

1. The serialized HTTP queue adds `/h3/status`, `/h3/generate`, `/h3/refine`, `/h3/request` and `/h3/free` with multipart tensor transfer, job polling, cancellation and cleanup. The public C ABI is unchanged. Compatible requests reuse the engine. A model change or memory pressure may still cause reloads or eviction.
2. The pipeline imports and exports native latents and conditioning, and accepts complete packed requests for replay. It copies each channel's preceding video and audio tail into the clean prefix, sets the masks and rebuilds the starting tensors with native noise scaling. Refinement freezes audio and uses the refined high-resolution video tail. There is no intermediate MP4 or video VAE round trip. Input references still require decoding and encoding.
3. Explicit window positions, prompts, image banks and frame anchors keep Qwen and DiT aligned on selected references. The patch also adjusts window buffers, checks LoRA order and audio inputs, and fixes a CuTe template issue on MSVC. It keeps Tela's quantization, attention and CUDA kernels.

## Agent access across two computers

Install the whole [skills/tela-h3](skills/tela-h3) directory in your agent's skills folder. It includes a [screenplay handoff](skills/tela-h3/references/drama-handoff.md), [node operations](skills/tela-h3/references/nodes.md), scheduling examples and scripts. Set `TELA_COMFY_URL` to the inference PC's ComfyUI address. Tela can stay on loopback port 8765 on that PC. The timeline API **has no authentication**. Use a trusted network and keep the endpoints off the public internet.

```powershell
python skills/tela-h3/scripts/timeline.py editors
python skills/tela-h3/scripts/timeline.py read --live
python skills/tela-h3/scripts/timeline.py plan --live --patch skills/tela-h3/references/multi.json
```

Use `files` to list media, `plan` for timing and `check` for asset validation. `apply` requires an open editor and its current revision. Read back the updated timeline. Saving the graph and queueing a render are separate operations.

## Two long-shot experiments

| A · Jensen Huang · 32 s · 4 windows | B · Donald Trump · 76 s · 7 windows |
|:---|:---|
| [![Three views of the subject returning after the glass breaks](research/glass32/preview.jpg)](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-glass32-zh-en.mp4) | [![Face and subtitle comparison during the hospital close-up](research/hospital76/preview.jpg)](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-hospital76-zh-en.mp4) |
| [Download MP4](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-glass32-zh-en.mp4) · [Bilingual notes in SRT](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-glass32-zh-en.srt) | [Download MP4](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-hospital76-zh-en.mp4) · [Bilingual notes in SRT](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/download/experiments-2026-12-09/Tela-H3-hospital76-zh-en.srt) |
| Does the requested likeness persist when the face comes back into view? | Compare the face and subtitles during the turn, then watch when the red digit appears. |

### How were the three views made?

**To evaluate the Bridge workflow, watch 02 at upper right.** Both edits start independently from the reference at upper left. Neither edit feeds into the other.

| Position and label | How the picture was made | What to compare |
|---|---|---|
| **Upper left 01 · Source clip** | An excerpt from the compilation, synchronized and scaled for display, with no AI face edit | Establish the actor's pose, camera path, bystanders, subtitles and title timing |
| **Upper right 02 · Tela H3 first pass** | ComfyUI sends each window's video, prompt and any enabled portrait to **MiniMax H3 Ref2VA**. Later windows lock the preceding audio and video latent tails. H3 redraws the entire picture in new frames. Node 04 feeds decoder 08 directly, bypassing upscale 05 and refine 06 | A face-only request can still change hair, clothing, bystanders, scenery and text. All nine latent continuity checks apply to this panel |
| **Lower left 03 · Independent local face swap** | Separate offline scripts locate faces with **SCRFD**, extract the target portrait features with **ArcFace**, synthesize a face with **InSwapper 128** and blend it into the source frame through a mask. This path does not run Tela | The camera motion and subtitles come from the source. Pixel-exact subtitle preservation was verified only on this panel's lossless master for B. The face-swap scripts are outside the Bridge workflow |

**The lower-right panel is a guide.** Its window and overlap indicators describe 02 and change when new frames begin. Each comparison starts at its own frame zero. All three views share the source audio. Panel numbers are independent of workflow node IDs.

**Where to pause** — At 25 seconds in A, compare the returning face. At 31 seconds in B, look at the lower edge of each view. The line containing 5,137 is missing in 02. At 70 seconds, the red digit is already visible in 02 and has yet to appear in 01.

[All files and checksums](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/tag/experiments-2026-12-09) · [Methods and measurements](docs/EXPERIMENTS.zh-CN.md) · [Implementation and limits](docs/RESEARCH.zh-CN.md)

**Source compilation**　[《流浪地球2》经典长镜头，全程高能合集！](https://www.bilibili.com/video/BV1FV411V7Tt/), uploaded to Bilibili by [w空丶](https://space.bilibili.com/570144366/) on August 7, 2023. Both experiments use picture and audio from this compilation of *The Wandering Earth II*. [Media and reuse terms](THIRD_PARTY_NOTICES.md)

## Evidence and limits

All nine audio/video prefix comparisons passed across the [two film experiments](docs/EXPERIMENTS.zh-CN.md). The requested identity was unstable in the 32-second shot. The 76-second shot achieved better close-ups, but a red title appeared 111 frames (4.625 seconds) early. Exact preservation of subtitle regions across 2,280 frames came from a separate local compositing experiment. Bridge has no face replacement or subtitle protection node. Both film tests decoded the first pass directly. A [separate two-stage control](research/control) exercised upscale, refinement, weight reuse and intermediate decode counts.

Run `python -B -m unittest discover -s tests -v`. With the optional Mie reference, all 87 tests passed. Without it, 86 passed and one was skipped. Two native checks passed and two skipped for lack of external fixtures. A fresh-machine build and maximum-length stress test are still open. The [research log](docs/RESEARCH.zh-CN.md) covers audio rounding, reference changes, failed runs and suggested follow-up measurements.

## License

The original Bridge nodes, workflows, tools, agent instructions and documentation are [MIT licensed](LICENSE). Modification, redistribution and commercial use are allowed with the copyright and license notice preserved. The Tela patch and modified engine remain subject to [Sfumato's license](tela/LICENSE), including its commercial terms. See [third-party notices and acknowledgments](THIRD_PARTY_NOTICES.md). Model and media rights are separate.
