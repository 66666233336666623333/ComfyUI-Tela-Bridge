"""Output for the transient ComfyUI text-generation graph."""


class PromptOutput:
    CATEGORY = "Tela Bridge/H3"
    FUNCTION = "run"
    OUTPUT_NODE = True
    RETURN_TYPES = ("STRING",)
    DESCRIPTION = "预览本地增强草稿并卸载本次使用的文本模型。时间轴会自动调用。"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"clip": ("CLIP",), "text": ("STRING", {"forceInput": True})}}

    @staticmethod
    def finish(clip, text, mm):
        # Keep the resident Tela engine and unrelated Comfy models untouched.
        offload = getattr(mm, "unload_model_and_clones", None)
        if offload is not None:
            offload(clip.patcher)
        else:
            import logging
            logging.warning("ComfyUI lacks targeted model offloading. Check free VRAM before H3 generation.")
        return {"ui": {"text": [text]}, "result": (text,)}

    def run(self, clip, text):
        import comfy.model_management as mm
        return self.finish(clip, text, mm)
