"""Maquina de estados do pedido. Trava: liberacao exige aprovacao + sinal (ou excecao auditada)."""

ALLOWED_TRANSITIONS = {
    "rascunho": {"aguardando_orcamento", "cancelado"},
    "aguardando_orcamento": {"aguardando_aprovacao", "cancelado"},
    "aguardando_aprovacao": {"aprovado", "cancelado"},
    "aprovado": {"aguardando_sinal", "liberado_producao", "cancelado"},
    "aguardando_sinal": {"liberado_producao", "cancelado"},
    "liberado_producao": {"em_producao", "cancelado"},
    "em_producao": {"pronto", "cancelado"},
    "pronto": {"entregue", "cancelado"},
    "entregue": set(),
    "cancelado": set(),
}

LABELS = {
    "rascunho": "Rascunho",
    "aguardando_orcamento": "Aguardando orçamento",
    "aguardando_aprovacao": "Aguardando aprovação",
    "aprovado": "Aprovado",
    "aguardando_sinal": "Aguardando sinal",
    "liberado_producao": "Liberado para produção",
    "em_producao": "Em produção",
    "pronto": "Pronto",
    "entregue": "Entregue",
    "cancelado": "Cancelado",
}


class WorkflowError(Exception):
    pass


def validar_transicao(
    estado_atual: str,
    novo_estado: str,
    aprovacao_registrada: bool = False,
    sinal_confirmado: bool = False,
    excecao_autorizada: bool = False,
    justificativa: str = "",
) -> bool:
    if novo_estado not in ALLOWED_TRANSITIONS.get(estado_atual, set()):
        raise WorkflowError(f"Transicao proibida: {estado_atual} -> {novo_estado}")
    if novo_estado == "liberado_producao":
        ok_padrao = aprovacao_registrada and sinal_confirmado
        ok_excecao = excecao_autorizada and bool(justificativa.strip())
        if not (ok_padrao or ok_excecao):
            raise WorkflowError(
                "Bloqueado: exige aprovacao e confirmacao de sinal (ou excecao auditada)."
            )
    if novo_estado == "cancelado" and not str(justificativa).strip():
        raise WorkflowError("Cancelamento exige motivo.")
    return True


def proximos_estados(estado_atual: str) -> list[str]:
    return sorted(ALLOWED_TRANSITIONS.get(estado_atual, set()))
