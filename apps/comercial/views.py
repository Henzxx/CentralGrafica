from decimal import Decimal

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.agenda.models import Client
from apps.core.ai_stub import (
    analisar_solicitacao,
    gerar_rascunho_whatsapp,
    sugerir_servico_complementar,
)
from apps.core.models import registrar_auditoria
from apps.core.workflow import WorkflowError, validar_transicao

from .forms import (
    CampaignForm,
    ClientForm,
    MaterialForm,
    OrderForm,
    PriceRuleForm,
    ProductForm,
    QuoteForm,
    QuoteItemForm,
    SupplierForm,
)
from .models import Campaign, Material, Order, PriceRule, Product, Quote, Supplier


# ---------- Clientes ----------
def cliente_lista(request):
    q = (request.GET.get("q") or "").strip()
    clientes = Client.objects.filter(ativo=True).annotate(
        n_pedidos=Count("orders", distinct=True), total_vendas=Sum("cash_entries__valor"))
    if q:
        clientes = clientes.filter(Q(nome__icontains=q) | Q(telefone__icontains=q)
                                   | Q(telefone_normalizado=q.replace(" ", "")))
    return render(request, "comercial/cliente_lista.html", {"clientes": clientes, "q": q, "form": ClientForm()})


@require_POST
def cliente_criar(request):
    form = ClientForm(request.POST)
    if form.is_valid():
        cliente = form.save()
        tel = cliente.telefone_normalizado
        duplicados = list(cliente.possiveis_duplicados.values_list("nome", flat=True)) if tel else []
        registrar_auditoria(request, "criar", "Client", cliente.pk, depois={"nome": cliente.nome})
        messages.success(request, "Cliente salvo.")
        if duplicados:
            messages.warning(request, f"Atenção: telefone já usado por {', '.join(duplicados)} — possível duplicidade.")
        return redirect("cliente_detalhe", pk=cliente.pk)
    messages.error(request, "Verifique nome/telefone do cliente.")
    return redirect("clientes")


def cliente_detalhe(request, pk):
    cliente = get_object_or_404(Client, pk=pk)
    sugestoes = sugerir_servico_complementar(cliente.produtos_comprados())
    # Motivo adicional por frequencia: servico comprado 2+ vezes
    from apps.comercial.models import OrderItem

    freq = (OrderItem.objects.filter(pedido__cliente=cliente).values("categoria")
            .annotate(n=Count("id")).filter(n__gte=2))
    sugestoes_freq = [{"servico_sugerido": f["categoria"], "motivo": f"cliente comprou '{f['categoria']}' {f['n']} vezes"}
                      for f in freq if f["categoria"]]
    return render(request, "comercial/cliente_detalhe.html", {
        "cliente": cliente, "historico": cliente.historico(),
        "sugestoes": sugestoes + sugestoes_freq,
        "duplicados": cliente.possiveis_duplicados,
    })


# ---------- Catalogo / fornecedores / regras ----------
def catalogo(request):
    return render(request, "comercial/catalogo.html", {
        "produtos": Product.objects.filter(ativo=True),
        "materiais": Material.objects.select_related("fornecedor").all(),
        "fornecedores": Supplier.objects.filter(ativo=True),
        "regras": PriceRule.objects.filter(ativa=True).select_related("produto"),
        "produto_form": ProductForm(), "material_form": MaterialForm(),
        "fornecedor_form": SupplierForm(), "regra_form": PriceRuleForm(),
        "atendimento_extraido": None,
    })


def _criar_simples(request, form_cls, redirect_name, entidade):
    form = form_cls(request.POST)
    if form.is_valid():
        obj = form.save()
        registrar_auditoria(request, "criar", entidade, obj.pk, depois={"nome": str(obj)[:120]})
        messages.success(request, f"{entidade} salvo(a).")
    else:
        messages.error(request, "Verifique os campos enviados.")
    return redirect(redirect_name)


@require_POST
def produto_criar(request):
    return _criar_simples(request, ProductForm, "catalogo", "Product")


@require_POST
def material_criar(request):
    return _criar_simples(request, MaterialForm, "catalogo", "Material")


@require_POST
def fornecedor_criar(request):
    return _criar_simples(request, SupplierForm, "catalogo", "Supplier")


@require_POST
def regra_criar(request):
    form = PriceRuleForm(request.POST)
    if form.is_valid():
        regra = form.save()
        registrar_auditoria(request, "criar", "PriceRule", regra.pk,
                            depois={"tipo": regra.tipo, "percentual": str(regra.percentual),
                                    "aprovado_por": regra.aprovado_por})
        messages.success(request, "Regra de preço salva. Orçamentos sem custo/regra seguem pendentes de revisão.")
    else:
        messages.error(request, "Verifique a regra de preço (percentual em fração: 1.00 = 100%).")
    return redirect("catalogo")


# ---------- Orcamentos ----------
def orcamento_lista(request):
    quotes = Quote.objects.select_related("cliente").order_by("-criado_em")
    return render(request, "comercial/orcamento_lista.html", {
        "orcamentos": quotes, "form": QuoteForm()})


@require_POST
def orcamento_criar(request):
    form = QuoteForm(request.POST)
    if form.is_valid():
        q = form.save()
        registrar_auditoria(request, "criar", "Quote", q.pk, depois={"cliente": str(q.cliente)})
        return redirect("orcamento_detalhe", pk=q.pk)
    messages.error(request, "Selecione o cliente do orçamento.")
    return redirect("orcamentos")


def orcamento_detalhe(request, pk):
    quote = get_object_or_404(Quote.objects.select_related("cliente"), pk=pk)
    calc = quote.recalcular()
    if calc["pendente_revisao"] and quote.status == "rascunho":
        quote.save(update_fields=["status"])
    return render(request, "comercial/orcamento_detalhe.html", {
        "orcamento": quote, "calc": calc, "item_form": QuoteItemForm(),
        "total_custo": calc["custo_total"], "total_preco": calc["preco_total"],
        "pendente": calc["pendente_revisao"],
    })


@require_POST
def orcamento_item_criar(request, pk):
    quote = get_object_or_404(Quote, pk=pk)
    form = QuoteItemForm(request.POST)
    if form.is_valid():
        item = form.save(commit=False)
        item.quote = quote
        item.save()
        registrar_auditoria(request, "adicionar_item", "QuoteItem", item.pk,
                            depois={"descricao": item.descricao, "quantidade": item.quantidade})
        messages.success(request, "Item adicionado. Custo/regra ausentes mantêm o orçamento pendente de revisão.")
    else:
        messages.error(request, "Verifique descrição/quantidade/custos do item.")
    return redirect("orcamento_detalhe", pk=pk)


@require_POST
def orcamento_aprovar(request, pk):
    quote = get_object_or_404(Quote, pk=pk)
    if quote.recalcular()["pendente_revisao"]:
        messages.error(request, "Orçamento pendente de revisão (custo/regra ausente): não pode ser aprovado como preço confirmado.")
        return redirect("orcamento_detalhe", pk=pk)
    quote.status = "aprovado"
    quote.aprovacao_data = timezone.now()
    quote.aprovacao_canal = request.POST.get("canal", "manual")
    quote.aprovacao_evidencia = request.POST.get("evidencia", "")
    quote.save(update_fields=["status", "aprovacao_data", "aprovacao_canal", "aprovacao_evidencia"])
    registrar_auditoria(request, "aprovar_orcamento", "Quote", pk,
                        depois={"canal": quote.aprovacao_canal, "evidencia": quote.aprovacao_evidencia})
    messages.success(request, "Aprovação do cliente registrada.")
    return redirect("orcamento_detalhe", pk=pk)


# ---------- Pedidos ----------
def pedido_lista(request):
    status_f = request.GET.get("status", "")
    pedidos = Order.objects.select_related("cliente").order_by("-criado_em")
    if status_f:
        pedidos = pedidos.filter(status=status_f)
    return render(request, "comercial/pedido_lista.html", {
        "pedidos": pedidos, "status_f": status_f, "form": OrderForm(), "status_choices": Order.STATUS})


@require_POST
def pedido_criar(request):
    form = OrderForm(request.POST)
    if form.is_valid():
        pedido = form.save(commit=False)
        pedido.status = "rascunho"
        if pedido.quote_id:
            pedido.aprovacao_registrada = pedido.quote.status == "aprovado"
            pedido.cliente = pedido.quote.cliente
        pedido.save()
        registrar_auditoria(request, "criar", "Order", pedido.pk, depois={"numero": pedido.numero})
        messages.success(request, f"Pedido {pedido.numero} criado.")
        return redirect("pedido_detalhe", pk=pedido.pk)
    messages.error(request, "Verifique cliente/orçamento do pedido.")
    return redirect("pedidos")


def pedido_detalhe(request, pk):
    pedido = get_object_or_404(Order.objects.select_related("cliente", "quote"), pk=pk)
    from apps.core.workflow import proximos_estados

    return render(request, "comercial/pedido_detalhe.html", {
        "pedido": pedido, "proximos": proximos_estados(pedido.status),
        "saldo": pedido.saldo, "total": pedido.total,
    })


@require_POST
def pedido_transicao(request, pk):
    pedido = get_object_or_404(Order, pk=pk)
    novo = request.POST.get("novo_estado", "")
    justificativa = request.POST.get("justificativa", "")
    perfil = getattr(request, "perfil", None)
    excecao = bool(request.POST.get("excecao_autorizada")) and bool(perfil and perfil.pode_excecao_producao)
    validacao_sinal = pedido.sinal_confirmado or Decimal(request.POST.get("sinal_valor") or 0) > 0
    antes = {"status": pedido.status}
    try:
        validar_transicao(
            estado_atual=pedido.status, novo_estado=novo,
            aprovacao_registrada=pedido.aprovacao_registrada or (pedido.quote_id and pedido.quote.status == "aprovado"),
            sinal_confirmado=validacao_sinal, excecao_autorizada=excecao, justificativa=justificativa)
    except WorkflowError as exc:
        messages.error(request, str(exc))
        return redirect("pedido_detalhe", pk=pk)
    pedido.status = novo
    if novo == "aguardando_sinal":
        pedido.aprovacao_registrada = True
    if request.POST.get("sinal_valor"):
        pedido.sinal_valor = Decimal(request.POST["sinal_valor"])
        pedido.sinal_confirmado = pedido.sinal_valor > 0
    if excecao and novo == "liberado_producao":
        pedido.excecao_justificativa = justificativa
    if novo == "cancelado":
        pedido.motivo_cancelamento = justificativa
    pedido.save()
    registrar_auditoria(request, "transicao_pedido", "Order", pk, antes=antes,
                        depois={"status": novo, "excecao": excecao, "justificativa": justificativa})
    if novo == "liberado_producao":
        pedido.gerar_tarefas_producao()
    messages.success(request, f"Pedido movido para '{pedido.get_status_display()}'.")
    return redirect("pedido_detalhe", pk=pk)


@require_POST
def pedido_sinal(request, pk):
    pedido = get_object_or_404(Order, pk=pk)
    valor = Decimal(request.POST.get("valor") or 0)
    forma = request.POST.get("forma_pagamento", "")
    pedido.sinal_valor = valor
    pedido.sinal_confirmado = valor > 0
    pedido.save(update_fields=["sinal_valor", "sinal_confirmado"])
    if valor > 0:
        from apps.financeiro.models import CashEntry

        CashEntry.objects.create(cliente=pedido.cliente, pedido=pedido, tipo="entrada",
                                 categoria="sinal", descricao=f"Sinal do pedido {pedido.numero}",
                                 valor=valor, forma_pagamento=forma, origem="pedido")
    registrar_auditoria(request, "confirmar_sinal", "Order", pk, depois={"valor": str(valor), "forma": forma})
    messages.success(request, "Sinal confirmado por usuário e lançado no caixa.")
    return redirect("pedido_detalhe", pk=pk)


# ---------- Atendimento (WhatsApp manual) ----------
def atendimento(request):
    extraido = rascunho = None
    if request.method == "POST":
        texto = request.POST.get("solicitacao", "")
        extraido = analisar_solicitacao(texto)
        rascunho = gerar_rascunho_whatsapp(extraido, request.POST.get("cliente", ""))
    return render(request, "comercial/atendimento.html", {"extraido": extraido, "rascunho": rascunho})


# ---------- Campanhas ----------
def campanha_lista(request):
    return render(request, "comercial/campanha_lista.html", {
        "campanhas": Campaign.objects.prefetch_related("produtos"), "form": CampaignForm()})


@require_POST
def campanha_criar(request):
    return _criar_simples(request, CampaignForm, "campanhas", "Campaign")
