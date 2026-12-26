"""Entrada de arquivos integrando o Organizador Grafica v3.2.0 a CentralGrafica.

- Le sidecars .meta.json gerados pelo Organizador (nome original + classificacao).
- Cria FileAsset idempotente por SHA-256 (duplicata nao duplica registro).
- Janela de estabilidade: arquivo recem-modificado (download em curso) e ignorado.
- _PRINT nunca e aprovado automaticamente (vai para conferencia humana na Central).
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings

from apps.agenda.models import Client
from apps.core.files_security import INCOMPLETE_SUFFIXES, validar_arquivo_entrada

from .models import FileAsset


def ler_sidecar(caminho: Path) -> dict:
    """Procura o sidecar do Organizador: <pasta>/.metadata/<nome>.meta.json,
    <pasta>/<nome>.meta.json ou <nome_sem_ext>.json ao lado do arquivo."""
    candidatos = [
        caminho.parent / ".metadata" / f"{caminho.name}.meta.json",
        caminho.parent / f"{caminho.name}.meta.json",
        caminho.with_suffix(".json"),
    ]
    # Raiz do fluxo (C:\GRAFICA_FLUXO\.metadata) quando a pasta de entrada e um subdir dela:
    for pai in caminho.parents:
        candidatos.append(pai / ".metadata" / f"{caminho.name}.meta.json")
    for cand in candidatos:
        try:
            if cand.is_file() and cand != caminho:
                dados = json.loads(cand.read_text(encoding="utf-8", errors="ignore"))
                if isinstance(dados, dict):
                    return {"_sidecar_path": str(cand), **dados}
        except Exception:  # noqa: BLE001 - sidecar invalido nao bloqueia a entrada
            continue
    return {}


def _cliente_por_nome(nome: str):
    if not nome:
        return None
    return Client.objects.filter(nome__iexact=nome, ativo=True).first()


def criar_asset_de_arquivo(caminho: Path, max_mb: int | None = None, registrar_auditoria_fn=None) -> dict:
    """Valida + registra um arquivo. Retorna dict com status:
    criado | duplicado | rejeitado | instavel (chaves extras conforme o caso)."""
    info = validar_arquivo_entrada(caminho, max_mb or settings.MAX_UPLOAD_MB)
    if not info["ok"]:
        return {"status": "rejeitado", "motivo": info["motivo"], "nome": caminho.name, **info}
    existente = FileAsset.objects.filter(sha256=info["sha256"]).first()
    if existente:
        return {"status": "duplicado", "nome": caminho.name, "asset_id": existente.pk, **info}
    sidecar = ler_sidecar(caminho)
    classif = sidecar.get("classificacao") or {}
    cliente_legado = (
        classif.get("cliente") or info.get("cliente_extraido") or ""
    )
    cliente = _cliente_por_nome(str(cliente_legado))
    categoria = info["categoria_sugerida"]
    # Sidecar do Organizador sugere categoria util (imprimir_agora/hoje_entrada/em_criacao
    # sao pastas do fluxo; mantemos a categoria de servico do nome quando reconhecida).
    if categoria == "revisao_manual" and classif.get("categoria"):
        categoria = str(classif["categoria"])
    asset = FileAsset.objects.create(
        nome_original=caminho.name,
        caminho=str(caminho),
        extensao=info["ext"],
        tamanho_bytes=info["tamanho_bytes"],
        sha256=info["sha256"],
        cliente=cliente,
        cliente_legado="" if cliente else str(cliente_legado),
        categoria_sugerida=categoria,
        estado_revisao="revisao_manual" if info["requer_aprovacao_manual"] else "recebido",
        preflight=info.get("preflight", {}),
        info_extraida={
            "nome": info.get("info_nome", {}),
            "is_print": info.get("is_print", False),
            "gabarito": info.get("gabarito"),
            "sidecar": {k: v for k, v in sidecar.items() if k != "_sidecar_path"},
            "sidecar_path": sidecar.get("_sidecar_path", ""),
        },
    )
    if registrar_auditoria_fn:
        registrar_auditoria_fn(asset)
    return {"status": "criado", "nome": caminho.name, "asset_id": asset.pk, **info}


def arquivo_estavel(caminho: Path, minutos: float) -> bool:
    if minutos <= 0:
        return True
    try:
        idade = datetime.now() - datetime.fromtimestamp(caminho.stat().st_mtime)
    except OSError:
        return False
    return idade >= timedelta(minutes=minutos)


def escanear_pasta(pasta: Path, max_mb: int = 25, apenas_estaveis_min: float = 0,
                   recursivo: bool = False, registrar_auditoria_fn=None) -> list[dict]:
    """Varre a pasta de entrada (nunca Downloads por padrao — INTAKE_DIR e configuravel).
    Relatorio por arquivo: criado/duplicado/rejeitado/instavel/incompleto."""
    relatorio = []
    if not pasta.exists():
        return relatorio
    caminhos = sorted(pasta.rglob("*")) if recursivo else sorted(pasta.iterdir())
    for caminho in caminhos:
        if not caminho.is_file() or caminho.name.startswith("."):
            continue
        if caminho.suffix.lower() in INCOMPLETE_SUFFIXES:
            relatorio.append({"nome": caminho.name, "status": "incompleto"})
            continue
        if not arquivo_estavel(caminho, apenas_estaveis_min):
            relatorio.append({"nome": caminho.name, "status": "instavel"})
            continue
        resultado = criar_asset_de_arquivo(caminho, max_mb, registrar_auditoria_fn)
        relatorio.append(resultado)
    return relatorio


def salvar_upload_seguro(destino: Path, dados: bytes) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():  # nunca sobrescrever original do cliente
        destino = destino.with_name(f"{destino.stem}__novo{destino.suffix}")
    destino.write_bytes(dados)
    return destino
