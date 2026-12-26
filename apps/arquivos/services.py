"""Utilitarios de entrada de arquivos (usados pelos testes e pela view de upload)."""
from pathlib import Path

from apps.core.files_security import validar_arquivo_entrada


def escanear_pasta(pasta: Path, max_mb: int = 25) -> list[dict]:
    """Varre a pasta dedicada (nunca Downloads) e devolve o relatorio por arquivo."""
    relatorio = []
    if not pasta.exists():
        return relatorio
    for caminho in sorted(pasta.iterdir()):
        if caminho.is_file():
            relatorio.append({"nome": caminho.name, **validar_arquivo_entrada(caminho, max_mb)})
    return relatorio


def salvar_upload_seguro(destino: Path, dados: bytes) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():  # nunca sobrescrever original do cliente
        unico = destino.with_name(f"{destino.stem}__novo{destino.suffix}")
        destino = unico
    destino.write_bytes(dados)
    return destino
