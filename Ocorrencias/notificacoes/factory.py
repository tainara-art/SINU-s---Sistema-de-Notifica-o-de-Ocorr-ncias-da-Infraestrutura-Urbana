"""Factory Method: escolhe como criar o adaptador de notificacao."""
from abc import ABC, abstractmethod

from .adapters import AdaptadorEmail, AdaptadorEmailDjango


class FabricaEmail(ABC):
    @abstractmethod
    def criar_adaptador(self) -> AdaptadorEmail:
        raise NotImplementedError


class FabricaEmailDjango(FabricaEmail):
    def criar_adaptador(self) -> AdaptadorEmail:
        return AdaptadorEmailDjango()
