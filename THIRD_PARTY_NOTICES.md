# Attribution and license boundaries · 许可范围与来源

The [MIT license](LICENSE) covers the independently authored Bridge nodes, web UI, workflow templates, tools, agent instructions and original documentation. The project is an independent integration. No upstream endorsement is implied.

[MIT 许可](LICENSE)适用于独立编写的 Bridge 节点、前端、工作流模板、工具、Agent 指令与原创文档。请保留版权与许可声明。下列组件另有条款。

| Component / 组件 | Source, role and scope / 来源、用途及范围 |
|---|---|
| Tela v0.5.1 | [Sfumato AI](https://github.com/sfumato-ai/tela/tree/v0.5.1) · [original license](tela/LICENSE) · [modified files and log](tela/changes.txt). The patch and patched Tela remain subject to the Sfumato Source-Available Community License, including its eligibility and commercial licensing provisions. Redistribution must retain the license, notices and modification disclosure. The root MIT license does not relicense Tela. |
| CUTLASS | The patch changes the vendored CuTe stride header for MSVC. Preserve [NVIDIA's notice](tela/CUTLASS-LICENSE.txt) and the copyright notices in upstream files. |
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) · [LBH H3 Latent Upscaler](https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler) | Installed independently. The wrapper calls the original 2D/3D nodes through ComfyUI's registry. 原插件、权重不随本仓库分发。 |
| [ComfyUI-Mie-Tela](https://github.com/MieMieeeee/ComfyUI-Mie-Tela) | Reference implementation for tensor packing and sigma parity. Optional tests use the user's separate checkout. No DLL or external repository is bundled. |
| [Drama Skills](https://github.com/zenstory-ai/drama-skills) | Optional upstream creative process. The included handoff maps shots to this workflow. No upstream skill installation is required. |
| Media and models | The [bilingual demonstrations](https://github.com/66666233336666623333/ComfyUI-Tela-Bridge/releases/tag/experiments-2026-12-09) and preview stills compare excerpts from an edited compilation of *The Wandering Earth II* with AI-generated edits. Audio comes from the reference clips. Film imagery, audio, likenesses and third-party media are outside the MIT grant. No endorsement or authentic appearance by either target person is implied. We do not distribute standalone source clips, model weights, portrait files or biometric embeddings. |

演示视频与预览画面包含《流浪地球 2》剪辑合集的片段以及 AI 合成对照，声音来自相应参考片段。影片、声音、人物肖像及第三方素材不在项目 MIT 授权范围内。请在复用前核对相应权利。演示不代表当事人真实出演或背书。

修改版 Tela 仍适用 [Sfumato 原始许可](tela/LICENSE)，包括适用主体、商业许可与再分发条件。再分发时保留许可、版权与修改说明。模型及素材权利需单独核对。
