"""Agente operacional (MVP1): texto+anexo -> revisão -> OS rascunho. Ponta a ponta via HTTP."""
import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.agenda.models import Client
from apps.arquivos.models import FileAsset
from apps.comercial.models import Order, OrderItem, Product
from apps.core.agente import extrair_valor_informado, interpretar_prazo
from apps.core.models import AuditLog, Profile

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
TEXTO_OK = ("Studio Alfa Teste, preciso de 250 cartoes de visita 9x5cm frente e verso, "
            "valor R$ 350,00, entrega sexta-feira")


@pytest.fixture
def padrao(db, settings, tmp_path):
    settings.INTAKE_DIR = tmp_path / "intake"
    perfil = Profile.objects.create(nome="Atendente Teste", papel="atendimento")
    cliente = Client.objects.create(nome="Studio Alfa Teste", telefone="(73) 99999-0001")
    produto = Product.objects.create(nome="Cartao de Visita", categoria="cartoes_visita")
    return perfil, cliente, produto


def _login(client, perfil):
    sessao = client.session
    sessao["perfil_nome"] = perfil.nome
    sessao.save()


def _pdf(nome="arte.pdf"):
    return SimpleUploadedFile(nome, PDF_BYTES, content_type="application/pdf")


def _confirmar(client, cliente_id, asset_ids=(), **extra):
    dados = {
        "cliente_id": str(cliente_id), "cliente_nome": "", "cliente_telefone": "",
        "produto_id": "", "descricao": "Cartao de Visita", "categoria": "cartoes_visita",
        "quantidade": "250", "medida": "9x5cm", "especificacoes": "9x5cm frente e verso",
        "valor": "350,00", "prazo": "2026-12-31", "texto_origem": TEXTO_OK,
        "asset_ids": [str(a) for a in asset_ids],
    }
    dados.update(extra)
    return client.post(reverse("agente_criar"), dados)


@pytest.mark.django_db
def test_interpretacao_prazo_e_valor():
    sabado = date(2026, 12, 26)  # sábado
    assert interpretar_prazo("entrega sexta-feira", sabado) == date(2027, 1, 1)
    assert interpretar_prazo("amanha", sabado) == date(2026, 12, 27)
    assert interpretar_prazo("hoje", sabado) == sabado
    assert interpretar_prazo("para 31/12", sabado) == date(2026, 12, 31)
    assert extrair_valor_informado("total R$ 1.200,00") == Decimal("1200.00")
    assert extrair_valor_informado("valor 80 reais") == Decimal("80.00")
    assert extrair_valor_informado("250 cartoes de visita") is None  # quantidade não vira valor


@pytest.mark.django_db
def test_fluxo_completo_preview_confirmar_e_os_rascunho(client, padrao):
    perfil, cliente, produto = padrao
    _login(client, perfil)
    resp = client.post(reverse("agente_prever"),
                       {"solicitacao": TEXTO_OK, "arquivos": _pdf("26-12_Studio_Cartao_9x5cm.pdf")})
    assert resp.status_code == 200
    corpo = resp.content.decode()
    assert "Revisar antes de salvar" in corpo
    nome_esperado = f"{timezone.localdate():%Y-%m-%d}_STUDIO_ALFA_TESTE_CARTAO_DE_VISITA_9X5CM.pdf"
    assert nome_esperado in corpo  # padrão AAAA-MM-DD_CLIENTE_SERVICO_MEDIDA maiúsculo
    assert Order.objects.count() == 0  # preview não cria nada
    asset = FileAsset.objects.get()

    resp = _confirmar(client, cliente.pk, [asset.pk], produto_id=str(produto.pk))
    assert resp.status_code == 302 and resp.url == reverse("pedido_detalhe", args=[Order.objects.get().pk])
    pedido = Order.objects.get()
    assert pedido.status == "rascunho"
    assert not pedido.aprovacao_registrada and not pedido.sinal_confirmado
    assert pedido.total == Decimal("350.00")  # valor digitado pelo usuário, não calculado
    item = OrderItem.objects.get(pedido=pedido)
    assert item.preco_unitario == Decimal("1.40") and item.quantidade == 250

    asset.refresh_from_db()
    assert asset.pedido_id == pedido.pk and asset.estado_revisao == "aprovado"
    agente_info = asset.info_extraida["agente"]
    assert agente_info["nome_sugerido"] == nome_esperado  # medida persistida, preview = banco
    assert agente_info["nome_organizado"] == nome_esperado
    organizado = Path(agente_info["caminho_organizado"])
    assert organizado.is_file() and organizado.read_bytes() == PDF_BYTES  # cópia criada
    assert organizado.parent.name == "organizados"
    caminho = Path(asset.caminho)
    assert caminho.exists() and caminho.read_bytes() == PDF_BYTES  # original preservado
    assert AuditLog.objects.filter(acao="criar_os_agente", objeto_id=str(pedido.pk)).exists()
    assert "Falar com o agente" in client.get(reverse("dashboard")).content.decode()


@pytest.mark.django_db
def test_preview_sem_valor_sinaliza_faltante(client, padrao):
    perfil, _cliente, _ = padrao
    _login(client, perfil)
    resp = client.post(reverse("agente_prever"),
                       {"solicitacao": "Studio Alfa Teste, 10 canecas, entrega amanha"})
    assert "Valor não informado" in resp.content.decode()


@pytest.mark.django_db
def test_cliente_ambiguo_exige_escolha_e_nome_novo_cria(client, padrao):
    perfil, _cliente, _ = padrao
    Client.objects.create(nome="Mercado Central", telefone="(73) 91111-1111")
    Client.objects.create(nome="Mercado Central", telefone="(73) 92222-2222")
    _login(client, perfil)
    resp = client.post(reverse("agente_prever"),
                       {"solicitacao": "Mercado Central, 2 banners 90x120cm, R$ 120, amanha"})
    corpo = resp.content.decode()
    assert "Cliente não confirmado" in corpo  # homônimos: não chuta
    assert Order.objects.count() == 0

    resp = _confirmar(client, "", [], cliente_nome="Padaria Nova Teste",
                      cliente_telefone="(73) 93333-3333", descricao="Banner 90x120cm",
                      categoria="banners", quantidade="2", valor="120,00")
    assert resp.status_code == 302
    pedido = Order.objects.get()
    assert pedido.cliente.nome == "Padaria Nova Teste"
    assert AuditLog.objects.filter(acao="criar", entidade="Client", objeto_id=str(pedido.cliente_id)).exists()


@pytest.mark.django_db
def test_executavel_rejeitado_e_submissao_vazia(client, padrao):
    perfil, _cliente, _ = padrao
    _login(client, perfil)
    resp = client.post(reverse("agente_prever"), {"solicitacao": "", "arquivos": []})
    assert resp.status_code == 302  # nada digitado/anexado: volta ao painel
    assert Order.objects.count() == 0

    exe = SimpleUploadedFile("foto.exe", b"MZ lixo", content_type="application/octet-stream")
    resp = client.post(reverse("agente_prever"), {"solicitacao": TEXTO_OK, "arquivos": exe})
    assert "não recebido" in resp.content.decode()
    assert not FileAsset.objects.filter(nome_original="foto.exe").exists()
    from django.conf import settings as dj_settings

    intake: Path = dj_settings.INTAKE_DIR
    assert not list(intake.rglob("*.exe"))  # executável nem toca o disco


@pytest.mark.django_db
def test_arquivo_ja_vinculado_nao_e_roubado_para_outra_os(client, padrao):
    perfil, cliente, _ = padrao
    _login(client, perfil)
    client.post(reverse("agente_prever"), {"solicitacao": TEXTO_OK, "arquivos": _pdf("arte_print.pdf")})
    asset = FileAsset.objects.get()
    _confirmar(client, cliente.pk, [asset.pk])
    primeiro = Order.objects.get()

    client.post(reverse("agente_prever"), {"solicitacao": TEXTO_OK, "arquivos": _pdf("arte_print.pdf")})
    _confirmar(client, cliente.pk, [asset.pk])  # mesmo SHA: mesmo asset, já vinculado
    asset.refresh_from_db()
    assert asset.pedido_id == primeiro.pk


@pytest.mark.django_db
def test_print_sinalizado_na_revisao(client, padrao):
    perfil, _cliente, _ = padrao
    _login(client, perfil)
    resp = client.post(reverse("agente_prever"),
                       {"solicitacao": TEXTO_OK, "arquivos": _pdf("26-12_Studio_Cartao_9x5cm_PRINT.pdf")})
    corpo = resp.content.decode()
    assert "conferir manualmente" in corpo
    assert "9X5CM_PRINT.pdf" in corpo


@pytest.mark.django_db
def test_confirmar_sem_cliente_nem_nome_falha_sem_criar(client, padrao):
    perfil, _cliente, _ = padrao
    _login(client, perfil)
    resp = _confirmar(client, "", [])
    assert resp.status_code == 302
    assert Order.objects.count() == 0
    assert not Order.objects.exists()


@pytest.mark.django_db
def test_asset_de_outro_cliente_e_ids_invalidos(client, padrao):
    perfil, cliente, _ = padrao
    outro = Client.objects.create(nome="Outra Loja Teste", telefone="(73) 94444-4444")
    _login(client, perfil)
    client.post(reverse("agente_prever"), {"solicitacao": TEXTO_OK, "arquivos": _pdf("arte2.pdf")})
    asset = FileAsset.objects.get()
    asset.cliente = outro
    asset.save(update_fields=["cliente"])
    # ids forjados/inválidos não derrubam; arquivo de outro cliente não é vinculado
    resp = _confirmar(client, cliente.pk, ["abc", "999999", asset.pk])
    assert resp.status_code == 302
    asset.refresh_from_db()
    assert asset.pedido_id is None


@pytest.mark.django_db
def test_widget_flutuante_do_agente_no_dashboard(client, padrao):
    perfil, _cliente, _ = padrao
    _login(client, perfil)
    corpo = client.get(reverse("dashboard")).content.decode()
    assert 'id="agente-fab"' in corpo and 'id="agente-pop"' in corpo
    assert 'name="solicitacao"' in corpo and 'name="arquivos"' in corpo
    assert 'id="agente-mic"' in corpo  # voz progressiva (feature-detect no JS)


@pytest.mark.django_db
def test_api_json_invalido_retorna_400(client):
    for nome in ("pricing_preview", "ai_draft_response"):
        resp = client.post(reverse(nome), data="lixo{{", content_type="application/json")
        assert resp.status_code == 400, nome
    resp = client.post(reverse("transition_order", args=[1]), data="lixo{{",
                       content_type="application/json")
    assert resp.status_code == 400
    resp = client.post(reverse("pricing_preview"),
                       data=json.dumps({"custo_insumo": "abc"}), content_type="application/json")
    assert resp.status_code == 400  # numérico inválido: 400, nunca 500


@pytest.mark.django_db
def test_submit_duplicado_nao_duplica_os(client, padrao):
    perfil, cliente, _ = padrao
    _login(client, perfil)
    html = client.post(reverse("agente_prever"), {"solicitacao": TEXTO_OK}).content.decode()
    chave = re.search(r'name="idempotency_key" value="([^"]+)"', html).group(1)
    r1 = _confirmar(client, cliente.pk, [], idempotency_key=chave)
    r2 = _confirmar(client, cliente.pk, [], idempotency_key=chave)
    assert Order.objects.count() == 1
    assert r1.url == r2.url == reverse("pedido_detalhe", args=[Order.objects.get().pk])


@pytest.mark.django_db
def test_prazo_passado_convertido_para_18h_horario_local(client, padrao):
    perfil, cliente, _ = padrao
    _login(client, perfil)
    _confirmar(client, cliente.pk, [], prazo="2026-12-31")
    pedido = Order.objects.get()
    assert pedido.prazo_prometido is not None
    assert timezone.localtime(pedido.prazo_prometido).hour == 18
