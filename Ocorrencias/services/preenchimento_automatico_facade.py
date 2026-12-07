from google.genai import errors as genai_errors
import httpx

from Fotos.services.exif_service import ExifService

from Integrations.ia.factories.gemini_factory import (
    GeminiFactory
)

from Ocorrencias.services.ocorrencia_builder import (
    OcorrenciaBuilder
)


class PreenchimentoAutomaticoFacade:
    """
    Facade responsável por coordenar todo o processo de
    preenchimento automático de uma ocorrência através
    de uma fotografia.
    """

    def processar(self, arquivo, sugerir=True):
        localizacao = ExifService.obter_localizacao(arquivo)
        builder = OcorrenciaBuilder().com_localizacao(localizacao)
        if not sugerir:
            return builder.construir()

        try:
            arquivo.seek(0)
            analise = GeminiFactory().criar_analisador().analisar(arquivo)
        except (ValueError, genai_errors.APIError, httpx.HTTPError):
            dados = builder.construir()
            dados["aviso"] = "Sugestões indisponíveis. Preencha a categoria e a descrição manualmente."
            return dados

        return builder.com_analise_ia(analise).construir()
