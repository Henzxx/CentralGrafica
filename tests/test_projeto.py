"""Testes do nucleo herdados do prototipo (pricing/workflow/arquivos) — assinaturas preservadas."""
from decimal import Decimal

import pytest

from apps.core.files_security import validar_arquivo_entrada
from apps.core.pricing import calcular_preco
from apps.core.workflow import WorkflowError, validar_transicao


def test_preco_acrescimo_100_nao_e_margem_100():
    res = calcular_preco(custo_insumo=Decimal("50.00"), mao_de_obra=Decimal("50.00"),
                         acrescimo_pct=Decimal("1.00"))
    assert res["status"] == "calculado"
    assert res["custo_total"] == Decimal("100.00")
    assert res["preco_sugerido"] == Decimal("200.00")
    assert res["margem_real_pct"] == Decimal("50.00")


def test_preco_pendente_sem_custo():
    res = calcular_preco(custo_insumo=Decimal(0), acrescimo_pct=Decimal("1.00"))
    assert res["status"] == "pendente_revisao"


def test_preco_margem_invalida():
    res = calcular_preco(custo_insumo=Decimal(100), margem_alvo_pct=Decimal("1.5"))
    assert res["status"] == "pendente_revisao"


def test_trava_producao_exige_aprovacao_e_sinal():
    with pytest.raises(WorkflowError):
        validar_transicao("aprovado", "liberado_producao", aprovacao_registrada=True, sinal_confirmado=False)
    assert validar_transicao("aguardando_sinal", "liberado_producao",
                             aprovacao_registrada=True, sinal_confirmado=True) is True
    assert validar_transicao("aguardando_sinal", "liberado_producao", excecao_autorizada=True,
                             justificativa="Cliente corporativo faturado") is True


def test_cancelamento_exige_motivo_e_transicao_proibida():
    with pytest.raises(WorkflowError):
        validar_transicao("em_producao", "cancelado")
    with pytest.raises(WorkflowError):
        validar_transicao("entregue", "rascunho")


@pytest.mark.django_db
def test_bloqueio_executavel_e_classificacao(tmp_path):
    # Fixture gerada no teste (clone limpo não tem entrada_arquivos/, que é gitignored).
    fitz = pytest.importorskip("pymupdf")
    p_ok = tmp_path / "cartao_visita_1000_frente_verso.pdf"
    _doc = fitz.open()
    _page = _doc.new_page(width=255, height=145)
    _page.insert_text((10, 20), "Cartao ficticio", fontname="helv")
    _doc.save(str(p_ok))
    _doc.close()
    info = validar_arquivo_entrada(p_ok)
    assert info["ok"] is True
    assert info["categoria_sugerida"] == "cartoes_visita"
    assert len(info["sha256"]) == 64

    p_exe = tmp_path / "malicioso.exe"
    p_exe.write_bytes(b"MZ")
    info_exe = validar_arquivo_entrada(p_exe)
    assert info_exe["ok"] is False
    assert info_exe["motivo"] == "extensao_executavel_bloqueada"


@pytest.mark.django_db
def test_arquivo_tipo_real_divergente_vai_para_revisao(tmp_path):
    p_bin = tmp_path / "arquivo_sem_padrao_xyz.bin"
    p_bin.write_bytes(b"conteudo ficticio sem padrao")
    info = validar_arquivo_entrada(p_bin)
    assert info["ok"] is True
    assert info["requer_aprovacao_manual"] is True
