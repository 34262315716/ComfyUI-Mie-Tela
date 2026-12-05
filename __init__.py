from comfy_api.latest import ComfyExtension

from .latent_node import TelaPikaLatent
from .nodes import TelaAddLoRA, TelaRender
from .refine_node import TelaRefineLatent
from .runtime_node import TelaCheckRuntime
from .sampler_node import TelaFL2VASampler, TelaH3Sampler, TelaRef2VASampler

WEB_DIRECTORY = "./js"


class TelaExtension(ComfyExtension):
    async def get_node_list(self):
        return [TelaFL2VASampler, TelaRef2VASampler, TelaCheckRuntime, TelaAddLoRA,
                TelaRender, TelaH3Sampler, TelaPikaLatent, TelaRefineLatent]


async def comfy_entrypoint():
    return TelaExtension()
