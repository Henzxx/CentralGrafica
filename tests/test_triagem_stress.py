"""Estresse da triagem: volume, idempotência, arquivos grandes/hostis e tempestade de falhas."""
import subprocess
import time
from unittest.mock import patch

import pytest
from django.test import override_settings

from apps.arquivos import triagem
from apps.arquivos.models import FileAsset
from apps.arquivos.services import criar_asset_de_arquivo, escanear_pasta, ingestar_downloads
from apps.arquivos.triagem import classificar
from apps.core.files_security import validar_arquivo_entrada


def _pdf(path, texto, w=595, h=842, paginas=1):
    fitz = pytest.importorskip("pymupdf")
    d = fitz.open()
    for _ in range(paginas):
        page = d.new_page(width=w, height=h)
        page.insert_text((30, 40), texto[:90], fontname="helv", fontsize=10)
    d.save(str(path))
    d.close()
    return path


@pytest.mark.django_db
def test_stress_200_arquivos_reconcilia_e_idempotente(tmp_path):
    fitz = pytest.importorskip("pymupdf")
    Image = pytest.importorskip("PIL.Image")
    pasta = tmp_path / "intake"
    pasta.mkdir()
    for i in range(100):
        p = pasta / f"curriculo_pessoa{i}.pdf"
        d = fitz.open()
        page = d.new_page(width=595, height=842)
        page.insert_text((30, 40), f"Curriculo Pessoa {i} experiencia", fontname="helv", fontsize=10)
        d.save(str(p))
        d.close()
    for i in range(100):
        Image.new("RGB", (320, 240), (i % 256, (i * 7) % 256, 90)).save(str(pasta / f"banner_loja{i}.png"))
    with override_settings(TRIAGEM_USAR_MODELO=False):
        t0 = time.monotonic()
        rel = escanear_pasta(pasta, apenas_estaveis_min=0)
        dt = time.monotonic() - t0
        assert FileAsset.objects.count() == 200
        assert sum(1 for r in rel if r["status"] == "criado") == 200
        assert dt < 180, f"varredura lenta demais: {dt:.1f}s"
        rel2 = escanear_pasta(pasta, apenas_estaveis_min=0)
        assert FileAsset.objects.count() == 200
        assert sum(1 for r in rel2 if r["status"] == "criado") == 0


@pytest.mark.django_db
def test_arquivo_acima_do_limite_rejeita_sem_chamar_modelo(tmp_path):
    p = tmp_path / "grande.pdf"
    with open(p, "wb") as f:
        f.write(b"%PDF-1.4\n")
        f.seek(26 * 1024 * 1024 - 1)
        f.write(b"\0")
    with patch.object(triagem, "consultar_modelo_opencode") as m, \
            override_settings(TRIAGEM_USAR_MODELO=True, MAX_UPLOAD_MB=25):
        res = criar_asset_de_arquivo(p)
    assert res["status"] == "rejeitado"
    assert m.call_count == 0
    assert FileAsset.objects.count() == 0


@pytest.mark.django_db
def test_tempestade_timeout_lote_conclui(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    pasta = tmp_path / "intake"
    pasta.mkdir()
    for i in range(20):
        Image.new("RGB", (200, 150), (i * 11 % 256, 40, 70)).save(str(pasta / f"amb{i}.png"))

    def boom(*a, **k):
        raise subprocess.TimeoutExpired("opencode", 1)

    with patch.object(triagem, "consultar_modelo_opencode", side_effect=boom), \
            override_settings(TRIAGEM_USAR_MODELO=True):
        t0 = time.monotonic()
        rel = escanear_pasta(pasta, apenas_estaveis_min=0)
        dt = time.monotonic() - t0
    assert dt < 30
    assert len(rel) == 20
    assert FileAsset.objects.count() == 20
    assert all(a.estado_revisao == "revisao_manual" for a in FileAsset.objects.all())


def test_pdf_60_paginas_extracao_limitada(tmp_path):
    texto = "Contrato " + ("clausula de servicos prestados " * 300)
    p = _pdf(tmp_path / "contrato_longo.pdf", texto, paginas=60)
    t0 = time.monotonic()
    r = classificar(p, info=validar_arquivo_entrada(p), clientes=[], usar_modelo=False)
    assert time.monotonic() - t0 < 15
    assert r["categoria"] == "IMPRESSAO"


@pytest.mark.django_db
def test_colisoes_de_nome_na_ingestao_sem_sobrescrever(tmp_path):
    fonte = tmp_path / "Downloads"
    destino = tmp_path / "intake"
    for i in range(12):
        sub = fonte / f"chat{i}"
        sub.mkdir(parents=True, exist_ok=True)
        _pdf(sub / "banner_loja.pdf", f"Banner versao {i} conteudo distinto {i}")
    with override_settings(TRIAGEM_USAR_MODELO=False):
        rel = ingestar_downloads(fonte, destino)
    assert sum(1 for r in rel if r["status"] == "criado") == 12
    arquivos = list((destino / "uploads").iterdir())
    assert len(arquivos) == 12
    assert len({f.name for f in arquivos}) == 12
    assert FileAsset.objects.count() == 12
