from io import BytesIO
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image, PngImagePlugin
from Fotos.services.privacidade import foto_anonima


class PrivacidadeTests(SimpleTestCase):
    def test_foto_anonima_preserva_pixels_sem_nome_nem_metadados(self):
        original = BytesIO()
        meta = PngImagePlugin.PngInfo()
        meta.add_text('Author', 'Identificador privado')
        Image.new('RGB', (8, 8), 'white').save(original, 'PNG', pnginfo=meta)
        foto = foto_anonima(SimpleUploadedFile('identificador.png', original.getvalue(), 'image/png'))
        self.assertNotIn('identificador', foto.name)
        with Image.open(foto) as imagem:
            self.assertEqual(imagem.size, (8, 8))
            self.assertNotIn('Author', imagem.info)
            self.assertFalse(imagem.getexif())
