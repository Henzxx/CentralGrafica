import json
import uuid
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.agenda.models import Client, WorkItem
from apps.arquivos.models import FileAsset
from apps.comercial.models import Order, Product, Quote
from apps.financeiro.models import CashEntry

from .agente import (
    criar_os_rascunho,
    montar_sugestao,
    parse_valor_campo,
    receber_uploads,
)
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
        "agora": agora,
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


def _ler_json(request):
    """(data, erro): JSON inválido vira 400, nunca 500."""
    try:
        return json.loads(request.body.decode("utf-8") or "{}"), None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, JsonResponse({"erro": "JSON inválido."}, status=400)


@require_POST
def pricing_preview(request):
    data, erro = _ler_json(request)
    if erro:
        return erro
    if not isinstance(data, dict):
        return JsonResponse({"erro": "Corpo JSON inválido."}, status=400)
    try:
        res = calcular_preco(
            custo_insumo=Decimal(str(data.get("custo_insumo", "0"))),
            acabamento=Decimal(str(data.get("acabamento", "0"))),
            mao_de_obra=Decimal(str(data.get("mao_de_obra", "0"))),
            embalagem=Decimal(str(data.get("embalagem", "0"))),
            refugo_pct=Decimal(str(data.get("refugo_pct", "0"))),
            taxas_pct=Decimal(str(data.get("taxas_pct", "0"))),
            acrescimo_pct=Decimal(str(data["acrescimo_pct"])) if data.get("acrescimo_pct") is not None else None,
            margem_alvo_pct=Decimal(str(data["margem_alvo_pct"]))
            if data.get("margem_alvo_pct") is not None else None,
        )
    except (InvalidOperation, ValueError, TypeError):
        return JsonResponse({"erro": "Valores numéricos inválidos."}, status=400)
    return JsonResponse({k: str(v) for k, v in res.items()})


@require_POST
def transition_order(request, order_id: int):
    """Compatibilidade com o prototipo + regra real quando o pedido existe."""
    data, erro = _ler_json(request)
    if erro:
        return erro
    if not isinstance(data, dict):
        return JsonResponse({"erro": "Corpo JSON inválido."}, status=400)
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
    data, erro = _ler_json(request)
    if erro:
        return erro
    if not isinstance(data, dict):
        return JsonResponse({"erro": "Corpo JSON inválido."}, status=400)
    texto = data.get("solicitacao", "")
    extraido = analisar_solicitacao(texto)
    return JsonResponse({**gerar_rascunho_whatsapp(extraido, data.get("cliente", "")), "extraido": extraido})


# ---------- Agente operacional (texto + anexos -> revisão -> OS rascunho) ----------
def agente_prever(request):
    """Recebe texto/anexos da barra do dashboard e mostra a sugestão para revisão.

    Efeito colateral limitado: anexos são ingeridos (registrados) pelo pipeline seguro;
    NADA é criado/vinculado/renomeado nesta etapa.
    """
    if request.method != "POST":
        return redirect("dashboard")
    texto = (request.POST.get("solicitacao") or request.POST.get("texto") or "").strip()
    uploads = request.FILES.getlist("arquivos")
    if not texto and not uploads:
        messages.error(request, "Digite o pedido ou anexe o arquivo base do cliente.")
        return redirect("dashboard")
    assets, problemas = receber_uploads(uploads)
    sugestao = montar_sugestao(texto, assets)
    return render(request, "core/agente_preview.html", {
        "sugestao": sugestao,
        "problemas": problemas,
        "clientes": Client.objects.filter(ativo=True),
        "produtos": Product.objects.filter(ativo=True),
        "texto_origem": texto,
        "idempotency_key": uuid.uuid4().hex,
    })


@require_POST
def agente_criar(request):
    """Confirmação humana: cria a OS em rascunho. Nunca aprova, sinaliza ou libera produção."""
    # Idempotência: reenvio (duplo clique/F5) com a mesma chave volta à OS já criada.
    chave = (request.POST.get("idempotency_key") or "").strip()
    usadas = request.session.get("agente_chaves_usadas") or {}
    if chave and usadas.get(chave) and Order.objects.filter(pk=usadas[chave]).exists():
        messages.warning(request, "Esta OS já foi criada (envio duplicado ignorado).")
        return redirect("pedido_detalhe", pk=usadas[chave])
    cliente = None
    cliente_id = (request.POST.get("cliente_id") or "").strip()
    if cliente_id:
        cliente = Client.objects.filter(pk=cliente_id, ativo=True).first()
        if cliente is None:
            messages.error(request, "Cliente selecionado não encontrado.")
            return redirect("dashboard")
    produto = None
    produto_id = (request.POST.get("produto_id") or "").strip()
    if produto_id:
        produto = Product.objects.filter(pk=produto_id, ativo=True).first()
    prazo = None
    prazo_raw = (request.POST.get("prazo") or "").strip()
    if prazo_raw:
        try:
            prazo = date.fromisoformat(prazo_raw)
        except ValueError:
            messages.error(request, "Prazo inválido: use uma data.")
            return redirect("dashboard")
    especificacoes = (request.POST.get("especificacoes") or "").strip()
    medida = (request.POST.get("medida") or "").strip()
    if medida and medida.lower() not in especificacoes.lower():
        especificacoes = f"{medida} {especificacoes}".strip()
    try:
        pedido, vinculados, ignorados, cliente_criado = criar_os_rascunho(
            cliente=cliente,
            cliente_nome=request.POST.get("cliente_nome", ""),
            cliente_telefone=request.POST.get("cliente_telefone", ""),
            produto=produto,
            descricao=request.POST.get("descricao", ""),
            categoria=request.POST.get("categoria", ""),
            quantidade=request.POST.get("quantidade") or 1,
            especificacoes=especificacoes,
            valor_total=parse_valor_campo(request.POST.get("valor", "")),
            prazo=prazo,
            texto_origem=request.POST.get("texto_origem", ""),
            asset_ids=request.POST.getlist("asset_ids"),
            perfil_nome=getattr(request, "perfil_nome", "") or "nao identificado",
        )
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("dashboard")
    if chave:
        usadas = dict(usadas)
        usadas[chave] = pedido.pk
        while len(usadas) > 20:  # mantém só as últimas 20 chaves na sessão
            usadas.pop(next(iter(usadas)))
        request.session["agente_chaves_usadas"] = usadas
    if cliente_criado:
        registrar_auditoria(request, "criar", "Client", pedido.cliente_id,
                            depois={"nome": pedido.cliente.nome, "origem": "agente"})
    registrar_auditoria(request, "criar_os_agente", "Order", pedido.pk, depois={
        "numero": pedido.numero, "cliente": str(pedido.cliente),
        "valor_informado": request.POST.get("valor", ""),
        "prazo": prazo.isoformat() if prazo else "",
        "arquivos_vinculados": [a.pk for a in vinculados],
        "status": pedido.status, "aprovacao_registrada": pedido.aprovacao_registrada,
        "sinal_confirmado": pedido.sinal_confirmado,
    })
    for asset in vinculados:
        registrar_auditoria(request, "classificar_arquivo", "FileAsset", asset.pk,
                            depois={"categoria": asset.categoria_aprovada,
                                    "pedido": pedido.numero, "origem": "agente"})
    if ignorados:
        messages.warning(request, "Arquivos não vinculados: " + "; ".join(
            f"{i['nome']} ({i['motivo']})" for i in ignorados))
    messages.success(
        request,
        f"OS {pedido.numero} criada em rascunho para {pedido.cliente}. "
        "Aprovação e sinal continuam manuais — nada foi liberado para produção.")
    return redirect("pedido_detalhe", pk=pedido.pk)


def import_sample_sheets(request):
    return JsonResponse({
        "status": "ok",
        "detalhe": "Use /arquivos/importar/ com os CSVs reais; amostras ficticias ficam em fixtures_ficticios/planilhas/",
    })
