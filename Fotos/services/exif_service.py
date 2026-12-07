from PIL import Image
from PIL.ExifTags import GPSTAGS, IFD
from math import isfinite


class ExifService:
    @staticmethod
    def converte_coordenada_em_decimal(G,M,S,PC):
        coordenada_decimal = G + ((M/60) + (S/3600))

        coordenada_decimal = (
         -coordenada_decimal
          if PC.upper() in ["S", "W"]
            else coordenada_decimal)
        return round(float(coordenada_decimal), 6)


    @staticmethod
    def extrair_exif(arquivo):
        with Image.open(arquivo) as imagem:
            return imagem.getexif()

    @staticmethod
    def extrair_gps(exif):
        if exif:
            gps_ifd = exif.get_ifd(IFD.GPSInfo)

            if not gps_ifd:
                return None

            gps = {}

            for tag_id, valor in gps_ifd.items():
                nome_tag = GPSTAGS.get(tag_id, tag_id)
                gps[nome_tag] = valor


            return gps
        return None

    @staticmethod
    def extrair_coordenadas(gps):
        if not gps:
            return None

        latitude = gps.get("GPSLatitude")
        latitude_ref = gps.get("GPSLatitudeRef")

        longitude = gps.get("GPSLongitude")
        longitude_ref = gps.get("GPSLongitudeRef")

        if not latitude or not latitude_ref or not longitude or not longitude_ref:
            return None

        def converter(partes, referencia, direcoes, limite):
            if isinstance(referencia, bytes):
                referencia = referencia.decode("ascii")
            if referencia not in direcoes:
                raise ValueError("Referência EXIF inválida.")
            graus, minutos, segundos = map(float, partes)
            if not (0 <= graus <= limite and 0 <= minutos < 60 and 0 <= segundos < 60):
                raise ValueError("Coordenadas EXIF inválidas.")
            decimal = graus + minutos / 60 + segundos / 3600
            if not isfinite(decimal) or decimal > limite:
                raise ValueError("Coordenadas EXIF fora do intervalo.")
            return ExifService.converte_coordenada_em_decimal(graus, minutos, segundos, referencia)

        return {
            "latitude": converter(latitude, latitude_ref, ("N", "S"), 90),
            "longitude": converter(longitude, longitude_ref, ("E", "W"), 180),
        }

    @staticmethod
    def obter_localizacao(arquivo):
        posicao = arquivo.tell()
        try:
            arquivo.seek(0)
            exif = ExifService.extrair_exif(arquivo)
            return ExifService.extrair_coordenadas(ExifService.extrair_gps(exif))
        except (OSError, ValueError, TypeError, AttributeError, ArithmeticError, SyntaxError, IndexError):
            return None
        finally:
            arquivo.seek(posicao)
