"""Entrada de arquivos integrando o Organizador Grafica v3.2.0 a CentralGrafica.

- Le sidecars .meta.json gerados pelo Organizador (nome original + classificacao).
- Cria FileAsset idempotente por SHA-256 (duplicata nao duplica registro).
- Janela de estabilidade: arquivo recem-modificado (download em curso) e ignorado.
- _PRINT nunca e aprovado automaticamente (vai para conferencia humana na Central).
"""
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings

from apps.agenda.models import Client
from apps.core.files_security import (
    INCOMPLETE_SUFFIXES,
    calcular_sha256,
    limpar_nome_seguro,
    validar_arquivo_entrada,
)

from .models import FileAsset
from .triagem import classificar as triagem_classificar
from .triagem import montar_nome_sugerido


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
    # Triagem MEGACÓPIAS (determinística local; modelo OpenCode só p/ ambíguos, se ligado).
    clientes_lista = list(Client.objects.filter(ativo=True).values_list("nome", flat=True))
    if cliente_legado and str(cliente_legado) not in clientes_lista:
        clientes_lista.append(str(cliente_legado))
    tri = triagem_classificar(
        caminho,
        info={**info, "cliente_extraido": str(cliente_legado)},
        clientes=clientes_lista,
        usar_modelo=bool(getattr(settings, "TRIAGEM_USAR_MODELO", False)),
    )
    if tri.get("cliente_existente"):
        cliente = Client.objects.filter(
            nome=tri["cliente_existente"], ativo=True).first() or cliente
    categoria = tri["categoria"]
    asset = FileAsset.objects.create(
        nome_original=caminho.name,
        caminho=str(caminho),
        extensao=info["ext"],
        tamanho_bytes=info["tamanho_bytes"],
        sha256=info["sha256"],
        cliente=cliente,
        cliente_legado="" if cliente else str(cliente_legado),
        categoria_sugerida=categoria,
        identificador_tema=tri["identificador_tema"],
        detalhes_tecnicos=tri["detalhes_tecnicos"],
        confianca_classificacao=tri["confianca"],
        motivo_classificacao=tri["motivo"],
        nome_sugerido=montar_nome_sugerido(tri, caminho),
        estado_revisao=tri["estado_sugerido"],
        preflight=info.get("preflight", {}),
        info_extraida={
            "nome": info.get("info_nome", {}),
            "is_print": info.get("is_print", False),
            "gabarito": info.get("gabarito"),
            "sidecar": {k: v for k, v in sidecar.items() if k != "_sidecar_path"},
            "sidecar_path": sidecar.get("_sidecar_path", ""),
            "triagem": {
                "confianca": tri["confianca"],
                "motivo": tri["motivo"],
                "sinais": tri["sinais"],
                "cliente_sugerido": tri["cliente_existente"],
                "categoria_legada": info.get("categoria_sugerida", ""),
            },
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


def copiar_sem_sobrescrever(origem: Path, destino: Path) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    alvo = destino
    n = 1
    while alvo.exists():
        alvo = destino.with_name(f"{destino.stem}_{n}{destino.suffix}")
        n += 1
    shutil.copy2(origem, alvo)
    return alvo


def _copiar_para_intake(origem: Path, destino_dir: Path) -> Path:
    destino_dir.mkdir(parents=True, exist_ok=True)
    destino = destino_dir / limpar_nome_seguro(origem.name)
    n = 1
    while destino.exists():
        destino = destino.with_name(f"{destino.stem}__v{n + 1}{destino.suffix}")
        n += 1
    shutil.copy2(origem, destino)
    return destino


def ingestar_downloads(fonte, destino=None, janela_minutos: float = 0, recursivo: bool = True,
                       registrar_auditoria_fn=None) -> list:
    """Lê a pasta-fonte (Downloads do WhatsApp), copia p/ INTAKE_DIR/uploads e registra.

    Original na fonte nunca é movido/apagado. Duplicado por SHA-256 é detectado ANTES de copiar.
    """
    fonte = Path(fonte)
    destino = Path(destino) if destino else settings.INTAKE_DIR
    uploads = destino / "uploads"
    if not fonte.exists():
        return [{"nome": str(fonte), "status": "fonte_ausente"}]
    caminhos = sorted(fonte.rglob("*")) if recursivo else sorted(fonte.iterdir())
    relatorio = []
    for caminho in caminhos:
        if not caminho.is_file() or caminho.name.startswith("."):
            continue
        if caminho.suffix.lower() in INCOMPLETE_SUFFIXES:
            relatorio.append({"nome": caminho.name, "status": "incompleto"})
            continue
        if not arquivo_estavel(caminho, janela_minutos):
            relatorio.append({"nome": caminho.name, "status": "instavel"})
            continue
        try:
            sha = calcular_sha256(caminho)
        except OSError:
            relatorio.append({"nome": caminho.name, "status": "rejeitado"})
            continue
        existente = FileAsset.objects.filter(sha256=sha).first()
        if existente:
            relatorio.append({"nome": caminho.name, "status": "duplicado", "asset_id": existente.pk})
            continue
        copia = _copiar_para_intake(caminho, uploads)
        res = criar_asset_de_arquivo(copia, settings.MAX_UPLOAD_MB, registrar_auditoria_fn)
        relatorio.append({"nome": caminho.name, "status": res["status"], **res})
    return relatorio


def arquivar_apos_aprovacao(asset, perfil: str = "") -> dict:
    """Cópia física pós-aprovação humana p/ ArquivosMegacopias (nunca move o original)."""
    categoria = asset.categoria_final or "revisao_manual"
    ja = (asset.info_extraida or {}).get("arquivamento") or {}
    if ja.get("categoria") == categoria and ja.get("destinos") and \
            all(Path(d).exists() for d in ja["destinos"]):
        return {"status": "ja_arquivado", "destinos": ja["destinos"]}
    origem = Path(asset.caminho or "")
    if not origem.exists():
        return {"status": "origem_ausente", "destinos": []}
    raiz = Path(getattr(settings, "ARQUIVOS_MEGACOPIAS_DIR", "ArquivosMegacopias"))
    nome = asset.nome_sugerido or asset.nome_original
    nome = Path(nome).name
    if categoria == "COMPROVANTE_MEGACOPIAS":
        alvos = [raiz / "2_FINANCEIRO_LIXO" / "Comprovantes_Megacopias" / nome]
    elif categoria == "LIXO":
        alvos = [raiz / "2_FINANCEIRO_LIXO" / "Descartes" / nome]
    elif categoria in ("IMPRESSAO", "ARTE_PRONTA", "REFERENCIA"):
        alvos = [raiz / "1_PRODUCAO" / nome]
        if asset.cliente:
            nome_pasta = str(asset.cliente.nome).replace("/", "_").replace("\\", "_")
            alvos.append(raiz / "Clientes" / nome_pasta / nome)
    else:
        alvos = [raiz / "3_REVISAO" / nome]
    destinos = [str(copiar_sem_sobrescrever(origem, a)) for a in alvos]
    info = dict(asset.info_extraida or {})
    info["arquivamento"] = {
        "categoria": categoria, "destinos": destinos,
        "quando": datetime.now().isoformat(timespec="seconds"), "por": perfil or asset.aprovado_por or "",
        "status": "arquivado",
    }
    asset.info_extraida = info
    asset.save(update_fields=["info_extraida"])
    return {"status": "arquivado", "destinos": destinos}


def salvar_upload_seguro(destino: Path, dados: bytes) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():  # nunca sobrescrever original do cliente
        destino = destino.with_name(f"{destino.stem}__novo{destino.suffix}")
    destino.write_bytes(dados)
    return destino
