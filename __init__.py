from comfy_api.latest import ComfyExtension

from .latent_node import TelaPikaLatent
from .nodes import TelaRender


class TelaExtension(ComfyExtension):
    async def get_node_list(self):
        return [TelaRender, TelaPikaLatent]


async def comfy_entrypoint():
    return TelaExtension()
