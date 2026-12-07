import os
import warnings

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

# Apenas imagens/fotos. PDFs, documentos, executáveis e outros anexos não são aceitos.
EXTENSOES_IMAGEM_PERMITIDAS = ['.jpg', '.jpeg', '.png', '.webp', '.gif', '.jfif']
TIPOS_MIME_IMAGEM_PERMITIDOS = {
    'image/jpeg',
    'image/png',
    'image/webp',
    'image/gif',
}
MAX_FOTOS_POR_OCORRENCIA = 5
MAX_BYTES_POR_FOTO = 10 * 1024 * 1024
FORMATOS_POR_EXTENSAO = {
    '.jpg': 'JPEG', '.jpeg': 'JPEG', '.jfif': 'JPEG',
    '.png': 'PNG', '.webp': 'WEBP', '.gif': 'GIF',
}


def validate_image_file(arquivo):
    """Valida se o upload é realmente uma imagem permitida."""
    if not arquivo:
        return arquivo

    if arquivo.size > MAX_BYTES_POR_FOTO:
        raise ValidationError('Cada foto deve ter até 10 MB.')

    nome = getattr(arquivo, 'name', '') or ''
    extensao = os.path.splitext(nome)[1].lower()
    if extensao not in EXTENSOES_IMAGEM_PERMITIDAS:
        raise ValidationError(
            'Tipo de arquivo não permitido. Envie somente fotos nos formatos: JPG, JPEG, PNG, WEBP, GIF ou JFIF.'
        )

    content_type = getattr(arquivo, 'content_type', None)
    if content_type and content_type.lower() not in TIPOS_MIME_IMAGEM_PERMITIDOS:
        raise ValidationError(
            'Tipo de arquivo inválido. O campo de foto aceita somente arquivos de imagem.'
        )

    try:
        posicao_atual = arquivo.tell() if hasattr(arquivo, 'tell') else None
    except Exception:
        posicao_atual = None

    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            arquivo.seek(0)
            with Image.open(arquivo) as imagem:
                if imagem.format != FORMATOS_POR_EXTENSAO[extensao]:
                    raise ValueError('Formato incompatível com a extensão.')
                imagem.verify()
            arquivo.seek(0)
            with Image.open(arquivo) as imagem:
                imagem.load()
    except (UnidentifiedImageError, OSError, ValueError,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ValidationError(
            'Arquivo inválido. Envie uma foto válida nos formatos JPG, JPEG, PNG, WEBP, GIF ou JFIF.'
        )
    finally:
        if hasattr(arquivo, 'seek'):
            arquivo.seek(posicao_atual or 0)

    return arquivo
