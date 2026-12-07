from rest_framework import generics
from rest_framework.permissions import IsAdminUser
from django.db.models.deletion import ProtectedError, RestrictedError
from rest_framework.response import Response
from Prefeitura.services import excluir_prefeitura
from Prefeitura.models import Prefeitura
from Prefeitura.serializers import PrefeituraSerializer

class PrefeituraListCreate(generics.ListCreateAPIView):
    permission_classes = [IsAdminUser]
    queryset = Prefeitura.objects.all()
    serializer_class = PrefeituraSerializer

class PrefeituraRetrieveUpdateDestroy(generics.RetrieveUpdateDestroyAPIView):
    def destroy(self, request, *args, **kwargs):
        try:
            excluir_prefeitura(self.get_object())
        except (ProtectedError, RestrictedError):
            return Response({'detail': 'O município possui ocorrências ou transferências vinculadas.'}, status=409)
        return Response(status=204)

    permission_classes = [IsAdminUser]
    queryset = Prefeitura.objects.all()
    serializer_class = PrefeituraSerializer
