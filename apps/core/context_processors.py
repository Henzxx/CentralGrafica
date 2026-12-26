def perfil(request):
    return {
        "perfil_nome": getattr(request, "perfil_nome", "") or request.session.get("perfil_nome", ""),
        "perfil": getattr(request, "perfil", None),
    }
