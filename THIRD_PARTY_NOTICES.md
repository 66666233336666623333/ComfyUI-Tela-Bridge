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
| Media and models | Model weights, movie footage, generated videos, portraits and biometric embeddings are not distributed. Use inputs and models for which you have the necessary rights. Measurements describe experiments, not endorsements or authentic footage. |

修改版 Tela 仍适用 [Sfumato 原始许可](tela/LICENSE)，包括适用主体、商业许可与再分发条件。再分发时保留许可、版权与修改说明。模型及素材权利需单独核对。
