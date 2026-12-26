"""Fluxo comercial ponta a ponta: cliente -> regra -> orcamento -> aprovacao -> pedido -> trava -> producao."""
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.agenda.models import Client, RecurringReceivable, WorkItem
from apps.comercial.models import Order, PriceRule, Product, Quote, QuoteItem
from apps.core.ai_stub import analisar_solicitacao, gerar_rascunho_whatsapp
from apps.core.models import AuditLog, Profile
from apps.financeiro.models import CashEntry


@pytest.fixture
def perfil_admin(db):
    return Profile.objects.create(nome="Admin Teste", papel="administrador")


@pytest.fixture
def cliente(db):
    return Client.objects.create(nome="Studio Alfa Teste", telefone="(73) 99999-0001")


def _quote_aprovavel(cliente):
    produto = Product.objects.create(nome="Cartao", categoria="cartoes_visita")
    PriceRule.objects.create(produto=produto, tipo="acrescimo", percentual=Decimal("1.00"),
                             aprovado_por="empresa (teste)")
    quote = Quote.objects.create(cliente=cliente)
    QuoteItem.objects.create(quote=quote, produto=produto, quantidade=1,
                             custo_unitario=Decimal("100.00"))
    return quote, produto


@pytest.mark.django_db
def test_cliente_telefone_normalizado_e_alerta_duplicidade(cliente):
    assert cliente.telefone_normalizado == "73999990001"
    outro = Client.objects.create(nome="Studio Alfa Filial", telefone="73 99999 0001")
    assert list(outro.possiveis_duplicados.values_list("nome", flat=True)) == ["Studio Alfa Teste"]


@pytest.mark.django_db
def test_orcamento_sem_regra_fica_pendente(cliente):
    quote = Quote.objects.create(cliente=cliente)
    QuoteItem.objects.create(quote=quote, descricao="Servico sem custo", quantidade=1,
                             custo_unitario=Decimal(50))
    calc = quote.recalcular()
    assert calc["pendente_revisao"] is True
    quote.refresh_from_db()
    assert quote.status == "pendente_revisao"


@pytest.mark.django_db
def test_orcamento_com_regra_calcula_e_aprova(cliente):
    quote, _ = _quote_aprovavel(cliente)
    calc = quote.recalcular()
    assert calc["pendente_revisao"] is False
    assert calc["preco_total"] == Decimal("200.00")


@pytest.mark.django_db
def test_pedido_so_libera_com_aprovacao_e_sinal(client, cliente, perfil_admin):
    quote, _ = _quote_aprovavel(cliente)
    quote.status = "aprovado"
    quote.aprovacao_data = timezone.now()
    quote.save()
    pedido = Order.objects.create(quote=quote, cliente=cliente, aprovacao_registrada=True)
    assert pedido.numero.startswith("PED-")
    client.session["perfil_nome"] = "Admin Teste"
    client.session.save()
    # sem sinal: bloqueado
    client.post(reverse("pedido_transicao", args=[pedido.pk]),
                {"novo_estado": "liberado_producao", "justificativa": ""})
    pedido.refresh_from_db()
    assert pedido.status == "rascunho"  # nem rascunho->liberado e permitido
    pedido.status = "aguardando_sinal"
    pedido.save()
    client.post(reverse("pedido_transicao", args=[pedido.pk]),
                {"novo_estado": "liberado_producao", "justificativa": ""})
    pedido.refresh_from_db()
    assert pedido.status == "aguardando_sinal"
    # com sinal confirmado pela tela: libera e gera tarefas (padrao do catalogo)
    client.post(reverse("pedido_sinal", args=[pedido.pk]),
                {"valor": "100.00", "forma_pagamento": "Pix"})
    assert CashEntry.objects.filter(pedido=pedido, tipo="entrada").exists()
    client.post(reverse("pedido_transicao", args=[pedido.pk]),
                {"novo_estado": "liberado_producao", "justificativa": ""})
    pedido.refresh_from_db()
    assert pedido.status == "liberado_producao"
    assert pedido.tarefas_producao.count() >= 1
    assert AuditLog.objects.filter(acao="confirmar_sinal", objeto_id=str(pedido.pk)).exists()


@pytest.mark.django_db
def test_excecao_somente_admin_ou_producao(client, cliente, perfil_admin):
    quote, _ = _quote_aprovavel(cliente)
    quote.status = "aprovado"
    quote.save()
    pedido = Order.objects.create(quote=quote, cliente=cliente, status="aguardando_sinal",
                                  aprovacao_registrada=True)
    # perfil consulta nao pode excepcionar
    Profile.objects.get_or_create(nome="Consulta Teste", defaults={"papel": "consulta"})
    s = client.session
    s["perfil_nome"] = "Consulta Teste"
    s.save()
    client.post(reverse("pedido_transicao", args=[pedido.pk]),
                {"novo_estado": "liberado_producao", "justificativa": "teste", "excecao_autorizada": "1"})
    pedido.refresh_from_db()
    assert pedido.status == "aguardando_sinal"
    # admin pode, com justificativa
    s["perfil_nome"] = "Admin Teste"
    s.save()
    client.post(reverse("pedido_transicao", args=[pedido.pk]),
                {"novo_estado": "liberado_producao", "justificativa": "Cliente corporativo faturado",
                 "excecao_autorizada": "1"})
    pedido.refresh_from_db()
    assert pedido.status == "liberado_producao"
    assert "faturado" in pedido.excecao_justificativa


@pytest.mark.django_db
def test_importacao_caixa_idempotente(client, tmp_path):
    csv_texto = ("data,cliente,telefone,servico,valor\n"
                 "2026-12-20,Studio Alfa Teste,73999990001,Cartao de Visita 1000un,180.00\n"
                 "2026-12-20,Studio Alfa Teste,73999990001,Cartao de Visita 1000un,180.00\n"
                 "2026-12-22,Padaria Modelo,73999990002,Banner 90x120,120.00\n")
    arquivo = BytesIO(csv_texto.encode())
    arquivo.name = "caixa_exemplo.csv"
    client.post(reverse("importar"), {"planilha": arquivo, "tipo": "caixa"})
    assert CashEntry.objects.filter(origem="importado").count() == 2  # duplicata ignorada
    arquivo2 = BytesIO(csv_texto.encode())
    arquivo2.name = "caixa_exemplo.csv"
    client.post(reverse("importar"), {"planilha": arquivo2, "tipo": "caixa"})
    assert CashEntry.objects.filter(origem="importado").count() == 2  # lote duplicado ignorado


@pytest.mark.django_db
def test_importador_legado_idempotente(tmp_path):
    dados = ('{"itens":[{"id":"abc123","titulo":"Academia","tipo":"compromisso","quem":"eu",'
             '"data":"2026-12-26","hora":"09:00","feito":false}],'
             '"recebimentos":[{"id":"r1","cliente":"Studio Alfa Teste","dia":10,"valor":500.0,'
             '"recebidos":{"2026-12":true}}]}')
    caminho = tmp_path / "legado.json"
    caminho.write_text(dados, encoding="utf-8")
    call_command("importar_central_legada", str(caminho))
    call_command("importar_central_legada", str(caminho))
    assert WorkItem.objects.filter(legacy_id="abc123").count() == 1
    rec = RecurringReceivable.objects.get(legacy_id="r1")
    assert rec.recebido_em("2026-12") is True


@pytest.mark.django_db
def test_alerta_60_minutos(client, cliente):
    prazo = timezone.now() + timedelta(minutes=30)
    Order.objects.create(cliente=cliente, prazo_prometido=prazo)
    resp = client.get("/api/alerts/due/")
    assert resp.status_code == 200
    assert len(resp.json()["alerts"]) == 1


@pytest.mark.django_db
def test_ai_stub_extracao_e_rascunho_sem_envio():
    ext = analisar_solicitacao("preciso de 1000 cartoes de visita frente e verso para sexta")
    assert ext["quantidade"].startswith("1000")
    assert ext["produto"] == "Cartao de Visita"  # plural sem acento tambem reconhece (bug corrigido)
    assert analisar_solicitacao("quero 2 banners")["produto"] == "Banner"
    # Marcador "TESTE FICTICIO N:" nao pode virar quantidade; medida nao e quantidade.
    ext_teste = analisar_solicitacao("TESTE FICTICIO 2: quero um banner de 90x120cm, entrega quinta-feira")
    assert ext_teste["quantidade"] == ""
    assert ext_teste["medida"] == "90x120cm"
    assert analisar_solicitacao("TESTE FICTICIO 3: preciso de 24 canecas")["quantidade"].startswith("24")
    rasc = gerar_rascunho_whatsapp(ext, "Studio Alfa")
    assert rasc["envio_automatico"] is False
    assert rasc["modo"] == "revisao_humana_obrigatoria"


@pytest.mark.django_db
def test_paginas_carregam(client):
    for url in [reverse("dashboard"), reverse("agenda"), reverse("clientes"), reverse("catalogo"),
                reverse("orcamentos"), reverse("pedidos"), reverse("quadro_producao"),
                reverse("arquivos"), reverse("caixa"), reverse("recebimentos"),
                reverse("campanhas"), reverse("atendimento"), reverse("importar"), reverse("perfil")]:
        assert client.get(url).status_code == 200, url
