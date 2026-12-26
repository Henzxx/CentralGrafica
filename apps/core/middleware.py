from .models import Profile


class PerfilMiddleware:
    """Expoe o perfil selecionado (sem senha) em request.perfil_nome / request.perfil."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        nome = request.session.get("perfil_nome", "")
        request.perfil_nome = nome
        request.perfil = None
        if nome:
            request.perfil = Profile.objects.filter(nome=nome, ativo=True).first()
        return self.get_response(request)
