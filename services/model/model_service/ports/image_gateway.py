"""Görsel modellerine giden yol. Gerçek hali adapters/litellm_images.py'de."""

from typing import Protocol

from model_service.domain.generated_image import GeneratedImage
from model_service.domain.image_options import ImageQuality


class ImageGateway(Protocol):
    async def generate(
        self, model: str, prompt: str, size: str, quality: ImageQuality
    ) -> GeneratedImage:
        """Tek görsel üretir. İstek hiç tekrar edilmez, çünkü her istek ücretli olabilir.

        Süre sınırını çağıran koyar (asyncio.timeout). Görsel gelmezse ProviderError fırlatır;
        may_be_billed sağlayıcının ücret almış olabileceğini söyler.
        """
        ...
