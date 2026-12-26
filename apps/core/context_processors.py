def perfil(request):
    return {
        "perfil_nome": getattr(request, "perfil_nome", "") or request.session.get("perfil_nome", ""),
        "perfil": getattr(request, "perfil", None),
    }


def agente_recente(request):
    """Últimas OSs criadas pelo agente (histórico rápido do widget flutuante)."""
    try:
        from .models import AuditLog

        recentes = []
        for item in AuditLog.objects.filter(acao="criar_os_agente").order_by("-criado_em")[:3]:
            depois = item.depois or {}
            recentes.append({
                "numero": depois.get("numero", ""),
                "cliente": depois.get("cliente", ""),
                "quando": item.criado_em,
            })
        return {"agente_recente": recentes}
    except Exception:  # noqa: BLE001 - widget nunca quebra a página
        return {"agente_recente": []}
