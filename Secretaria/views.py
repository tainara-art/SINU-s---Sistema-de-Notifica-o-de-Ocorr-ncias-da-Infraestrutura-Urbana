from rest_framework import generics
from django.db.models.deletion import ProtectedError
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from .gestao import excluir_secretaria, secretarias_gerenciaveis
from .models import Secretaria
from .serializers import SecretariaSerializer

class GestaoSecretaria:
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return secretarias_gerenciaveis(self.request.user)

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.get_queryset()


class SecretariaListCreate(GestaoSecretaria, generics.ListCreateAPIView):
    serializer_class = SecretariaSerializer

class SecretariaRetrieveUpdateDestroy(GestaoSecretaria, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = SecretariaSerializer

    def destroy(self, request, *args, **kwargs):
        try:
            excluir_secretaria(self.get_object())
        except ProtectedError:
            return Response({'detail': 'Há ocorrências ou transferências vinculadas à secretaria.'}, status=409)
        return Response(status=status.HTTP_204_NO_CONTENT)
