"""Integracao Organizador v3.2.0 -> CentralGrafica: nomenclatura, sidecar, preflight PyMuPDF, scan agendavel."""
import json
import zipfile

import pytest
from django.core.management import call_command
from django.urls import reverse

from apps.arquivos.models import FileAsset
from apps.core.files_security import (
    extrair_cliente_de_metadados_cdr,
    identificar_gabarito_asset,
    parsear_info_nome,
    preflight,
    validar_arquivo_entrada,
)

PDF_MINIMO = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F1 4 0 R>>>>>>endobj\n4 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"


def test_parse_nomenclatura_padrao():
    info = parsear_info_nome("26-12_Padaria_Banner_90x120_PRINT.pdf")
    assert info["data"] == "26-12"
    assert info["cliente"] == "Padaria"
    assert info["servico"] == "Banner"
    assert info["medida"] == "90x120"
    assert info["is_print"] is True


def test_gabarito_asset():
    assert identificar_gabarito_asset("logo_empresa.svg") == "Vetores_e_Logos"
    assert identificar_gabarito_asset("faca_banner.ai") == "Facas_e_Moldes"
    assert identificar_gabarito_asset("cartao_visita.pdf") is None


@pytest.mark.django_db
def test_cliente_de_metadados_cdr_zip(tmp_path):
    cdr = tmp_path / "26-12_Padaria_Cartao.cdr"
    with zipfile.ZipFile(cdr, "w") as z:
        z.writestr("docProps/core.xml", "<metadata><dc:creator>Padaria Modelo</dc:creator></metadata>")
    assert extrair_cliente_de_metadados_cdr(cdr) == "Padaria Modelo"


@pytest.mark.django_db
def test_preflight_pdf_gerado_com_pymupdf(tmp_path):
    fitz = pytest.importorskip("pymupdf")
    pdf = tmp_path / "26-12_Teste_Cartao_9x5.pdf"
    doc = fitz.open()
    page = doc.new_page(width=255, height=142)  # ~90x50mm
    page.insert_text((10, 20), "Teste", fontname="helv")
    doc.save(str(pdf))
    doc.close()
    res = preflight(pdf)
    assert res["aprovacao_automatica"] is False
    detalhe = res["detalhe"]
    assert detalhe is not None
    assert detalhe["dimensoes_mm"][0] > 80
    # Sem bleed box/fonte embutida: alertas presentes (auxiliar, confirmacao e humana)
    assert detalhe["alertas"]


@pytest.mark.django_db
def test_validar_entrada_expoe_info_nome_e_print(tmp_path):
    pdf = tmp_path / "26-12_Padaria_Banner_90x120_PRINT.pdf"
    pdf.write_bytes(PDF_MINIMO)
    info = validar_arquivo_entrada(pdf)
    assert info["ok"] is True
    assert info["is_print"] is True
    assert info["cliente_extraido"] == "Padaria"
    assert info["requer_aprovacao_manual"] is True  # _PRINT nunca e automatico


@pytest.mark.django_db
def test_scan_com_sidecar_e_dedup_e_janela(tmp_path):
    pdf = tmp_path / "26-12_Padaria_Banner_90x120_PRINT.pdf"
    pdf.write_bytes(PDF_MINIMO)
    meta_dir = tmp_path / ".metadata"
    meta_dir.mkdir()
    sidecar = {
        "original_name": pdf.name,
        "classificacao": {"categoria": "imprimir_agora", "cliente": "Padaria Modelo",
                          "servico": "Banner", "medida": "90x120", "is_print": True, "confianca": 80},
        "hash_sha256": "x",
    }
    (meta_dir / f"{pdf.name}.meta.json").write_text(json.dumps(sidecar), encoding="utf-8")

    # Janela de estabilidade: arquivo recem-criado e ignorado com --estavel-min 30
    call_command("escanear_entrada", f"--pasta={tmp_path}", "--estavel-min=30")
    assert FileAsset.objects.count() == 0

    # Sem janela: registra 1x com dados do sidecar; segunda varredura nao duplica
    call_command("escanear_entrada", f"--pasta={tmp_path}", "--estavel-min=0")
    call_command("escanear_entrada", f"--pasta={tmp_path}", "--estavel-min=0")
    assert FileAsset.objects.count() == 1
    asset = FileAsset.objects.get()
    assert asset.cliente_legado == "Padaria Modelo"  # sidecar tem precedencia sobre o nome
    assert asset.info_extraida["sidecar"]["classificacao"]["categoria"] == "imprimir_agora"
    assert asset.estado_revisao == "revisao_manual"  # _PRINT exige conferencia humana


@pytest.mark.django_db
def test_pagina_monitor_carrega(client):
    resp = client.get(reverse("monitor_arquivos"))
    assert resp.status_code == 200
    assert "Monitor de arquivos" in resp.content.decode("utf-8", "ignore")
