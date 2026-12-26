from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.models import registrar_auditoria

from .models import ETAPA_LABELS, ETAPAS_QUADRO, ProductionTask


def quadro(request):
    tarefas = ProductionTask.objects.select_related("pedido__cliente", "responsavel").order_by(
        "pedido__prazo_prometido", "id")
    colunas = []
    for etapa in ETAPAS_QUADRO:
        colunas.append({"etapa": etapa, "label": ETAPA_LABELS.get(etapa, etapa),
                        "tarefas": [t for t in tarefas if t.etapa == etapa]})
    outras = [t for t in tarefas if t.etapa not in ETAPAS_QUADRO]
    if outras:
        colunas.append({"etapa": "outras", "label": "Etapas do catálogo", "tarefas": outras})
    return render(request, "producao/quadro.html", {"colunas": colunas, "total": tarefas.count()})


@require_POST
def tarefa_acao(request, pk):
    tarefa = get_object_or_404(ProductionTask, pk=pk)
    acao = request.POST.get("acao", "")
    antes = {"status": tarefa.status}
    if acao == "iniciar":
        tarefa.iniciar()
    elif acao == "concluir":
        tarefa.concluir()
    elif acao == "bloquear":
        tarefa.status = "bloqueada"
        tarefa.motivo_bloqueio = request.POST.get("motivo", "")
        tarefa.save(update_fields=["status", "motivo_bloqueio"])
    elif acao == "retrabalho":
        tarefa.retrabalho += 1
        tarefa.save(update_fields=["retrabalho"])
    registrar_auditoria(request, f"producao_{acao}", "ProductionTask", pk, antes=antes,
                        depois={"status": tarefa.status})
    messages.success(request, "Etapa de produção atualizada.")
    return redirect("quadro_producao")
