import json
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.agenda.models import WorkItem
from apps.arquivos.models import FileAsset
from apps.comercial.models import Order, Quote
from apps.financeiro.models import CashEntry

from .ai_stub import analisar_solicitacao, gerar_rascunho_whatsapp
from .models import Profile, registrar_auditoria
from .pricing import calcular_preco
from .workflow import WorkflowError, validar_transicao


def healthcheck(request):
    return JsonResponse({"status": "ok", "servico": "CentralGrafica", "modo": "lan_prototipo"})


def perfil_selecionar(request):
    if request.method == "POST":
        nome = (request.POST.get("perfil_nome") or "").strip()
        if nome:
            perfil, _ = Profile.objects.get_or_create(nome=nome)
            request.session["perfil_nome"] = perfil.nome
            registrar_auditoria(request, "selecionar_perfil", "Profile", perfil.pk, depois={"perfil": nome})
            return redirect(request.POST.get("next") or "dashboard")
    return render(request, "core/perfil.html", {"perfis": Profile.objects.filter(ativo=True)})


def dashboard(request):
    hoje = timezone.localdate()
    agora = timezone.now()
    pedidos_abertos = Order.objects.exclude(status__in=("entregue", "cancelado"))
    ctx = {
        "hoje": hoje,
        "pedidos_abertos": pedidos_abertos.count(),
        "aguardando_sinal": pedidos_abertos.filter(status="aguardando_sinal").count(),
        "orcamentos_aguardando": Quote.objects.filter(status__in=("aguardando_aprovacao", "pendente_revisao")).count(),
        "arquivos_pendentes": FileAsset.objects.filter(
            estado_revisao__in=("recebido", "revisao_manual")).count(),
        "em_producao": pedidos_abertos.filter(status="em_producao").count(),
        "entregas_hoje": WorkItem.objects.filter(data=hoje, feito=False).count(),
        "atrasados": WorkItem.objects.filter(data__lt=hoje, feito=False).exclude(data=None).count()
        + pedidos_abertos.filter(prazo_prometido__lt=agora).count(),
        "recebimentos_mes": CashEntry.objects.filter(tipo="entrada", data__year=hoje.year, data__month=hoje.month).count(),
        "pedidos_recentes": pedidos_abertos.order_by("prazo_prometido")[:8],
        "tarefas_hoje": WorkItem.objects.filter(data=hoje).order_by("hora", "titulo")[:10],
        "alertas_60min": alerts_due_list(),
    }
    return render(request, "core/dashboard.html", ctx)


def alerts_due_list(minutos=None):
    lead = settings.ALERT_LEAD_MINUTES if minutos is None else minutos
    agora, limite = timezone.now(), timezone.now() + timedelta(minutes=lead)
    alertas = []
    for pedido in Order.objects.exclude(status__in=("entregue", "cancelado")).filter(
            prazo_prometido__gte=agora, prazo_prometido__lte=limite).order_by("prazo_prometido"):
        alertas.append({
            "tipo": "pedido", "id": pedido.pk, "numero": pedido.numero,
            "cliente": str(pedido.cliente), "prazo": pedido.prazo_prometido.isoformat(),
            "mensagem": f"Pedido {pedido.numero} ({pedido.cliente}) vence em até {lead} min",
        })
    for item in WorkItem.objects.filter(feito=False, data=timezone.localdate()).exclude(hora=None):
        from datetime import datetime

        prazo = timezone.make_aware(datetime.combine(item.data, item.hora))
        if agora <= prazo <= limite:
            alertas.append({
                "tipo": "item", "id": item.pk, "titulo": item.titulo,
                "cliente": item.cliente_legado or (str(item.cliente) if item.cliente_id else ""),
                "prazo": prazo.isoformat(),
                "mensagem": f"Compromisso '{item.titulo}' em até {lead} min",
            })
    return alertas


@require_POST
def pricing_preview(request):
    data = json.loads(request.body.decode("utf-8") or "{}")
    res = calcular_preco(
        custo_insumo=Decimal(str(data.get("custo_insumo", "0"))),
        acabamento=Decimal(str(data.get("acabamento", "0"))),
        mao_de_obra=Decimal(str(data.get("mao_de_obra", "0"))),
        embalagem=Decimal(str(data.get("embalagem", "0"))),
        refugo_pct=Decimal(str(data.get("refugo_pct", "0"))),
        taxas_pct=Decimal(str(data.get("taxas_pct", "0"))),
        acrescimo_pct=Decimal(str(data["acrescimo_pct"])) if data.get("acrescimo_pct") is not None else None,
        margem_alvo_pct=Decimal(str(data["margem_alvo_pct"])) if data.get("margem_alvo_pct") is not None else None,
    )
    return JsonResponse({k: str(v) for k, v in res.items()})


@require_POST
def transition_order(request, order_id: int):
    """Compatibilidade com o prototipo + regra real quando o pedido existe."""
    data = json.loads(request.body.decode("utf-8") or "{}")
    try:
        validar_transicao(
            estado_atual=data.get("estado_atual", ""),
            novo_estado=data.get("novo_estado", ""),
            aprovacao_registrada=bool(data.get("aprovacao_registrada", False)),
            sinal_confirmado=bool(data.get("sinal_confirmado", False)),
            excecao_autorizada=bool(data.get("excecao_autorizada", False)),
            justificativa=str(data.get("justificativa", "")),
        )
        return JsonResponse({"order_id": order_id, "status": "ok", "estado": data.get("novo_estado")})
    except WorkflowError as exc:
        return JsonResponse({"order_id": order_id, "status": "bloqueado", "motivo": str(exc)}, status=409)


def due_alerts(request):
    return JsonResponse({"lead_minutes": settings.ALERT_LEAD_MINUTES, "alerts": alerts_due_list()})


@require_POST
def ai_draft_response(request):
    data = json.loads(request.body.decode("utf-8") or "{}")
    texto = data.get("solicitacao", "")
    extraido = analisar_solicitacao(texto)
    return JsonResponse({**gerar_rascunho_whatsapp(extraido, data.get("cliente", "")), "extraido": extraido})


def import_sample_sheets(request):
    return JsonResponse({
        "status": "ok",
        "detalhe": "Use /arquivos/importar/ com os CSVs reais; amostras ficticias ficam em fixtures_ficticios/planilhas/",
    })
