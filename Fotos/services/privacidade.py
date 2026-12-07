from io import BytesIO
from uuid import uuid4

from django.core.files.base import ContentFile
from PIL import Image, ImageOps


def foto_anonima(arquivo):
    """Guarda somente os pixels da primeira imagem, sem nome original, EXIF ou comentários."""
    arquivo.seek(0)
    with Image.open(arquivo) as origem:
        imagem = ImageOps.exif_transpose(origem)
        imagem.thumbnail((2560, 2560))
        pixels = imagem.convert('RGB')
        pixels.info.clear()
        destino = BytesIO()
        pixels.save(destino, format='JPEG', quality=90)
    return ContentFile(destino.getvalue(), name=f'{uuid4().hex}.jpg')
