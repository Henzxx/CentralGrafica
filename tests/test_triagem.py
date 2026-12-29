"""Triagem MEGACÓPIAS: matriz de cenários hipotéticos por tipo de arquivo (sintéticos)."""
import hashlib
import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from django.test import override_settings

from apps.agenda.models import Client
from apps.arquivos import triagem
from apps.arquivos.models import FileAsset
from apps.arquivos.services import criar_asset_de_arquivo, escanear_pasta, ingestar_downloads
from apps.arquivos.triagem import (
    camelizar_tema,
    classificar,
    montar_nome_sugerido,
    normalizar_texto,
)
from apps.core.files_security import validar_arquivo_entrada

# CNPJ ficticio de teste (o real fica só no .env local, nunca versionado)
CNPJ_FMT = "98.765.432/0001-10"
CNPJ_DIG = "98765432000110"


def pdf_texto(tmp_path, nome, texto, w=595, h=842):
    fitz = pytest.importorskip("pymupdf")
    p = tmp_path / nome
    d = fitz.open()
    page = d.new_page(width=w, height=h)
    page.insert_textbox(fitz.Rect(20, 20, w - 20, h - 20), texto, fontname="helv", fontsize=10)
    d.save(str(p))
    d.close()
    return p


def imagem(tmp_path, nome, modo="RGB", tamanho=(800, 600), cor=None):
    Image = pytest.importorskip("PIL.Image")
    p = tmp_path / nome
    cor = cor if cor is not None else ((200, 30, 30) if modo == "RGB" else 180)
    Image.new(modo, tamanho, cor).save(str(p))
    return p


def classif(path, clientes=None, usar_modelo=False):
    info = validar_arquivo_entrada(path) if path.suffix.lower() != ".exe" else None
    return classificar(path, info=info, clientes=clientes or [], usar_modelo=usar_modelo)


# ---------- helpers puros ----------
def test_normalizar_texto_remove_acentos_e_caixa():
    assert normalizar_texto("  Padaria   PÃO Quente! ") == "padaria pao quente!"
    assert normalizar_texto("Comprovante_PIX") == "comprovante_pix"


def test_camelizar_tema_limita_3_palavras_sem_acento():
    assert camelizar_tema("padaria pão quente do bairro centro") == "PadariaPaoQuente"
    assert camelizar_tema("curriculo joao silva") == "CurriculoJoaoSilva"
    assert camelizar_tema("!!! 123 ---") == "SemIdentificacao"
    assert all(ord(c) < 128 for c in camelizar_tema("aniversário da maria"))


# ---------- comprovantes ----------
@override_settings(MEGACOPIAS_CNPJ=CNPJ_FMT, MEGACOPIAS_NOMES=["MEGACÓPIAS", "MEGACOPIAS", "MEGA CÓPIAS"])
def test_comprovante_mega_pdf_com_cnpj_formatado(tmp_path):
    p = pdf_texto(tmp_path, "comprovante_pix.pdf",
                  f"Comprovante de transferencia Pix\nFavorecido: MEGACÓPIAS\nCNPJ: {CNPJ_FMT}\nValor: R$ 150,00")
    r = classif(p)
    assert r["categoria"] == "COMPROVANTE_MEGACOPIAS"
    assert r["confianca"] == "alta"
    assert r["estado_sugerido"] == "recebido"


@override_settings(MEGACOPIAS_CNPJ=CNPJ_DIG, MEGACOPIAS_NOMES=["MEGACÓPIAS"])
def test_comprovante_mega_so_pelo_nome_confianca_media(tmp_path):
    p = pdf_texto(tmp_path, "pix.pdf", "Comprovante Pix\nDestinatario: Megacopias\nValor R$ 50,00")
    r = classif(p)
    assert r["categoria"] == "COMPROVANTE_MEGACOPIAS"
    assert r["confianca"] == "media"


def test_comprovante_terceiros_vira_lixo_em_quarentena(tmp_path):
    p = pdf_texto(tmp_path, "comprovante.pdf",
                  "Comprovante de Pix\nFavorecido: Loja XYZ Ltda\nCNPJ: 12.345.678/0001-90\nValor: R$ 99,00")
    r = classif(p)
    assert r["categoria"] == "LIXO"
    assert r["estado_sugerido"] == "revisao_manual"  # 3_REVISAO ate humano confirmar


def test_boleto_terceiros_pelo_nome_vira_lixo(tmp_path):
    p = pdf_texto(tmp_path, "boleto_luz.pdf", "Boleto bancario vencimento 10/01 valor 120,00 codigo de barras")
    r = classif(p)
    assert r["categoria"] == "LIXO"
    assert r["estado_sugerido"] == "revisao_manual"


def test_documento_pessoal_lixo_sem_persistir_numero(tmp_path):
    p = pdf_texto(tmp_path, "documento.pdf", "RG 12.345.678 CPF 123.456.789-00 CNH comprovante de residencia")
    r = classif(p)
    assert r["categoria"] == "LIXO"
    assert "123456789" not in json.dumps(r) and "123.456" not in json.dumps(r)


# ---------- impressao / arte / referencia ----------
def test_curriculo_pdf_vira_impressao(tmp_path):
    p = pdf_texto(tmp_path, "curriculo_joao_silva.pdf", "Curriculo Joao Silva\nObjetivo: designer\nExperiencia profissional...")
    r = classif(p)
    assert r["categoria"] == "IMPRESSAO"
    assert r["identificador_tema"] == "CurriculoJoaoSilva"
    assert "A4" in r["detalhes_tecnicos"]


def test_contrato_pdf_vira_impressao(tmp_path):
    p = pdf_texto(tmp_path, "contrato_prestacao.pdf", "Contrato de prestacao de servicos clausula primeira do objeto...")
    assert classif(p)["categoria"] == "IMPRESSAO"


def test_cartao_visita_pdf_vira_arte_pronta(tmp_path):
    p = pdf_texto(tmp_path, "cartao_visita_joao.pdf", "Joao Silva designer telefone")
    r = classif(p)
    assert r["categoria"] == "ARTE_PRONTA"
    assert "CartaoVisita" in r["detalhes_tecnicos"]


def test_banner_png_colorido_e_cinza_detalhes(tmp_path):
    p = imagem(tmp_path, "banner_promocao.png")
    r = classif(p)
    assert r["categoria"] == "ARTE_PRONTA"
    assert "Banner" in r["detalhes_tecnicos"] and "Colorido" in r["detalhes_tecnicos"]
    g = imagem(tmp_path, "foto_pb.png", modo="L")
    rg = classif(g)
    assert "PretoEBranco" in rg["detalhes_tecnicos"]


def test_logo_vira_referencia(tmp_path):
    p = imagem(tmp_path, "logo_padaria.png", tamanho=(400, 400))
    assert classif(p)["categoria"] == "REFERENCIA"


def test_print_whatsapp_vira_lixo_mas_referencia_vence(tmp_path):
    p = imagem(tmp_path, "print_whatsapp_conversa.png", tamanho=(1080, 1920))
    assert classif(p)["categoria"] == "LIXO"
    ref = imagem(tmp_path, "print_instagram_logo_padaria.png", tamanho=(1080, 1920))
    assert classif(ref)["categoria"] == "REFERENCIA"


def test_print_vira_revisao_manual_sempre(tmp_path):
    p = pdf_texto(tmp_path, "26-12_Padaria_Banner_90x120_PRINT.pdf", "Banner padaria")
    r = classif(p)
    assert r["categoria"] == "ARTE_PRONTA"
    assert r["estado_sugerido"] == "revisao_manual"


# ---------- cliente / tema / desconhecido ----------
def test_cliente_existente_exato_sem_acento(tmp_path):
    p = pdf_texto(tmp_path, "padaria pao quente banner.pdf", "Banner")
    r = classif(p, clientes=["Padaria Pão Quente", "Oficina Central"])
    assert r["cliente_existente"] == "Padaria Pão Quente"
    assert r["identificador_tema"] == "PadariaPaoQuente"


def test_cliente_parcial_nao_casa(tmp_path):
    p = pdf_texto(tmp_path, "padaria_banner.pdf", "Banner")
    r = classif(p, clientes=["Padaria Pão Quente"])
    assert r["cliente_existente"] is None


def test_desconhecido_cai_em_revisao(tmp_path):
    p = tmp_path / "arquivo_sem_padrao_xyz.bin"
    p.write_bytes(b"conteudo qualquer")
    r = classif(p)
    assert r["categoria"] == "revisao_manual"
    assert r["confianca"] == "baixa"
    assert r["estado_sugerido"] == "revisao_manual"


def test_editaveis_sem_sinal_vao_para_revisao(tmp_path):
    psd = tmp_path / "arte.psd"
    psd.write_bytes(b"8BPS" + b"\x00" * 32)
    assert classif(psd)["categoria"] == "revisao_manual"
    cdr = pdf_texto(tmp_path, "banner_festa.cdr", "x")  # conteudo pdf, nome de banner -> arte pelo nome
    assert classif(cdr)["categoria"] == "ARTE_PRONTA"


def test_nome_sugerido_contem_categoria_tema_e_extensao(tmp_path):
    p = pdf_texto(tmp_path, "banner_padaria.pdf", "Banner")
    r = classif(p)
    nome = montar_nome_sugerido(r, p)
    assert "ARTE_PRONTA" in nome and r["identificador_tema"] in nome and nome.endswith(".pdf")
    assert "/" not in nome and "\\" not in nome and all(ord(c) < 128 for c in nome)


# ---------- modelo opencode (mockado) ----------
def test_modelo_ambiguo_classifica_em_revisao(tmp_path):
    p = imagem(tmp_path, "img_4821.png")
    fake = {"categoria": "REFERENCIA", "cliente_existente": None,
            "identificador_tema": "LogoCliente", "detalhes_tecnicos": "Logo-Colorido"}
    with patch.object(triagem, "consultar_modelo_opencode", return_value=fake):
        r = classificar(p, info=validar_arquivo_entrada(p), clientes=[], usar_modelo=True)
    assert r["categoria"] == "REFERENCIA"
    assert r["confianca"] == "media"
    assert r["estado_sugerido"] == "revisao_manual"


def test_modelo_invalido_timeout_ou_ausente_cai_em_revisao(tmp_path):
    p = imagem(tmp_path, "img_9999.png")
    for fake in (None, {"categoria": "QUALQUER"}, {"categoria": 123}):
        with patch.object(triagem, "consultar_modelo_opencode", return_value=fake):
            r = classificar(p, info=validar_arquivo_entrada(p), clientes=[], usar_modelo=True)
        assert r["categoria"] == "revisao_manual"


def test_consultar_modelo_parseia_json_envolto_em_texto(tmp_path):
    p = imagem(tmp_path, "x.png")
    ok = subprocess.CompletedProcess([], 0, stdout='Claro! {"categoria": "ARTE_PRONTA", "cliente_existente": null, "identificador_tema": "BannerLoja", "detalhes_tecnicos": "Banner-Colorido"} fim', stderr="")
    with patch.object(triagem.subprocess, "run", return_value=ok):
        r = triagem.consultar_modelo_opencode(p, [], timeout=5)
    assert r["categoria"] == "ARTE_PRONTA"
    ruim = subprocess.CompletedProcess([], 0, stdout="sem json nenhum", stderr="erro")
    with patch.object(triagem.subprocess, "run", return_value=ruim):
        assert triagem.consultar_modelo_opencode(p, [], timeout=5) is None
    with patch.object(triagem.subprocess, "run", side_effect=subprocess.TimeoutExpired("opencode", 5)):
        assert triagem.consultar_modelo_opencode(p, [], timeout=5) is None


# ---------- integracao com o servico de ingestao ----------
@pytest.mark.django_db
@override_settings(MEGACOPIAS_CNPJ=CNPJ_DIG, MEGACOPIAS_NOMES=["MEGACÓPIAS"], TRIAGEM_USAR_MODELO=False)
def test_criar_asset_grava_triagem(tmp_path):
    p = pdf_texto(tmp_path, "comprovante.pdf", f"Comprovante Pix Favorecido MEGACÓPIAS CNPJ {CNPJ_DIG}")
    res = criar_asset_de_arquivo(p)
    assert res["status"] == "criado"
    a = FileAsset.objects.get()
    assert a.categoria_sugerida == "COMPROVANTE_MEGACOPIAS"
    assert a.identificador_tema and a.detalhes_tecnicos and a.nome_sugerido.endswith(".pdf")
    assert a.confianca_classificacao in ("alta", "media")
    assert "triagem" in a.info_extraida


@pytest.mark.django_db
def test_dedup_nao_rechama_modelo(tmp_path):
    p = imagem(tmp_path, "desconhecida.png")
    fake = {"categoria": "REFERENCIA", "cliente_existente": None, "identificador_tema": "TemaX", "detalhes_tecnicos": "Logo"}
    with patch.object(triagem, "consultar_modelo_opencode", return_value=fake) as m, \
            override_settings(TRIAGEM_USAR_MODELO=True):
        assert criar_asset_de_arquivo(p)["status"] == "criado"
        chamadas_1 = m.call_count
        assert criar_asset_de_arquivo(p)["status"] == "duplicado"
    assert chamadas_1 >= 1 and m.call_count == chamadas_1


@pytest.mark.django_db
def test_executavel_rejeitado_sem_asset(tmp_path):
    p = tmp_path / "malicioso.exe"
    p.write_bytes(b"MZ")
    assert criar_asset_de_arquivo(p)["status"] == "rejeitado"
    assert FileAsset.objects.count() == 0


@pytest.mark.django_db
def test_scan_lote_misto_reconcilia_e_respeita_janela(tmp_path):
    a = pdf_texto(tmp_path, "curriculo_ana.pdf", "Curriculo Ana Souza experiência")
    exe = tmp_path / "x.exe"
    exe.write_bytes(b"MZ")
    b = imagem(tmp_path, "banner_loja.png")
    rel = escanear_pasta(tmp_path, apenas_estaveis_min=30)
    assert all(r["status"] in ("instavel", "rejeitado") for r in rel)
    assert FileAsset.objects.count() == 0
    rel2 = escanear_pasta(tmp_path, apenas_estaveis_min=0)
    assert FileAsset.objects.count() == 2
    assert {r["nome"] for r in rel2} == {a.name, exe.name, b.name}
    escanear_pasta(tmp_path, apenas_estaveis_min=0)
    assert FileAsset.objects.count() == 2  # idempotente


@pytest.mark.django_db
def test_tempestade_de_timeout_conclui_tudo_em_revisao(tmp_path):
    for i in range(5):
        imagem(tmp_path, f"amb{i}.png", cor=(30 * i + 10, 50, 90))  # bytes distintos (dedup SHA)
    def boom(*a, **k):
        raise subprocess.TimeoutExpired("opencode", 1)
    with patch.object(triagem, "consultar_modelo_opencode", side_effect=boom), \
            override_settings(TRIAGEM_USAR_MODELO=True):
        rel = escanear_pasta(tmp_path, apenas_estaveis_min=0)
    assert FileAsset.objects.count() == 5
    assert all(a.estado_revisao == "revisao_manual" for a in FileAsset.objects.all())
    assert len(rel) == 5


@pytest.mark.django_db
def test_ingestar_downloads_preserva_original_e_idempotente(tmp_path):
    fonte = tmp_path / "Downloads" / "WhatsApp"
    fonte.mkdir(parents=True)
    p = pdf_texto(fonte, "banner_loja.pdf", "Banner da loja")
    destino = tmp_path / "intake"
    h0 = hashlib.sha256(p.read_bytes()).hexdigest()
    rel = ingestar_downloads(fonte, destino)
    assert [r["status"] for r in rel] == ["criado"]
    assert hashlib.sha256(p.read_bytes()).hexdigest() == h0  # original intacto
    a = FileAsset.objects.get()
    assert Path(a.caminho).parent == destino / "uploads"
    n_intake = len(list((destino / "uploads").iterdir()))
    ingestar_downloads(fonte, destino)
    assert FileAsset.objects.count() == 1
    assert len(list((destino / "uploads").iterdir())) == n_intake  # sem copiar de novo


@pytest.mark.django_db
def test_arquivar_apos_aprovacao_copia_e_idempotente(tmp_path):
    from apps.arquivos.services import arquivar_apos_aprovacao
    cliente = Client.objects.create(nome="Padaria Pão Quente")
    p = pdf_texto(tmp_path, "banner_padaria.pdf", "Banner")
    criar_asset_de_arquivo(p)
    a = FileAsset.objects.get()
    a.cliente = cliente
    a.categoria_aprovada = "ARTE_PRONTA"
    a.estado_revisao = "aprovado"
    a.save()
    with override_settings(ARQUIVOS_MEGACOPIAS_DIR=str(tmp_path / "mega")):
        r1 = arquivar_apos_aprovacao(a, perfil="Atendimento")
        assert r1["status"] == "arquivado"
        destinos = r1["destinos"]
        assert len(destinos) == 2 and all(Path(d).exists() for d in destinos)
        r2 = arquivar_apos_aprovacao(a, perfil="Atendimento")
        assert r2["status"] == "ja_arquivado"
        total = sum(1 for f in (tmp_path / "mega").rglob("*") if f.is_file())
        assert total == 2  # nada duplicado


@pytest.mark.django_db
def test_lista_renderiza_select_e_botao_downloads(client, tmp_path):
    from django.urls import reverse
    p = pdf_texto(tmp_path, "curriculo_ana.pdf", "Curriculo Ana")
    with override_settings(TRIAGEM_USAR_MODELO=False):
        criar_asset_de_arquivo(p)
    resp = client.get(reverse("arquivos"))
    corpo = resp.content.decode("utf-8", "ignore")
    assert resp.status_code == 200
    assert "COMPROVANTE_MEGACOPIAS" in corpo and "Escanear Downloads" in corpo


@pytest.mark.django_db
def test_view_escanear_downloads_registra(client, tmp_path):
    from django.urls import reverse
    fonte = tmp_path / "Downloads"
    fonte.mkdir()
    pdf_texto(fonte, "banner_loja.pdf", "Banner")
    destino = tmp_path / "intake"
    with override_settings(DOWNLOAD_DIR=str(fonte), INTAKE_DIR=destino, TRIAGEM_USAR_MODELO=False):
        resp = client.post(reverse("escanear_downloads"))
    assert resp.status_code == 302
    assert FileAsset.objects.count() == 1


@pytest.mark.django_db
def test_monitor_mostra_contadores_da_triagem(client, tmp_path):
    from django.urls import reverse
    p = pdf_texto(tmp_path, "curriculo_ana.pdf", "Curriculo Ana")
    with override_settings(TRIAGEM_USAR_MODELO=False):
        criar_asset_de_arquivo(p)
    resp = client.get(reverse("monitor_arquivos"))
    assert resp.status_code == 200
    corpo = resp.content.decode("utf-8", "ignore")
    assert "IMPRESSAO" in corpo
