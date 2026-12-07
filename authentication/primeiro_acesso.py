from django.shortcuts import redirect
from django.urls import reverse
from rest_framework.authentication import TokenAuthentication, SessionAuthentication
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication


class PrimeiroAcessoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and request.user.must_change_password:
            troca = reverse('frontend:alterar_senha')
            if request.path not in (troca, reverse('frontend:logout')):
                return redirect(troca)
        return self.get_response(request)


class VerificarSenha:
    def authenticate(self, request):
        resultado = super().authenticate(request)
        if resultado and resultado[0].must_change_password:
            raise PermissionDenied('Acesse o SINUs e altere a senha temporária.')
        return resultado


class JwtInstitucional(VerificarSenha, JWTAuthentication):
    pass


class TokenInstitucional(VerificarSenha, TokenAuthentication):
    pass


class SessaoInstitucional(VerificarSenha, SessionAuthentication):
    pass
