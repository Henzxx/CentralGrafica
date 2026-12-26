"""Seguranca de arquivos recebidos: nunca executar, validar extensao/tamanho, hash SHA-256."""
import hashlib
import re
from pathlib import Path

BLOCKED_EXTENSIONS = {".exe", ".bat", ".cmd", ".ps1", ".sh", ".msi", ".com", ".scr", ".vbs", ".js"}
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".cdr", ".ai", ".psd", ".svg", ".zip", ".xlsx", ".csv"}

# Assinaturas (magic numbers) para validar o tipo real, nao apenas a extensao.
MAGIC = {
    ".pdf": [b"%PDF"],
    ".png": [b"\x89PNG\r\n\x1a\n"],
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".zip": [b"PK\x03\x04"],
    ".xlsx": [b"PK\x03\x04"],
}
KEYWORDS = {
    "caneca": "canecas",
    "banner": "banners",
    "fachada": "banners",
    "cartao": "cartoes_visita",
    "cracha": "crachas",
    "adesivo": "adesivos",
    "panfleto": "panfletos",
    "folder": "panfletos",
    "camiseta": "estamparia",
    "moletom": "estamparia",
}


def calcular_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def categoria_sugerida_por_nome(nome: str) -> str:
    low = nome.lower()
    for k, cat in KEYWORDS.items():
        if k in low:
            return cat
    return "revisao_manual"


def _tipo_real_ok(file_path: Path, ext: str) -> bool:
    assinaturas = MAGIC.get(ext)
    if not assinaturas:
        return True  # formatos vetoriais/proprietarios (.cdr/.ai/.psd/.svg): sem assinatura confiavel
    with open(file_path, "rb") as f:
        head = f.read(16)
    return any(head.startswith(sig) for sig in assinaturas)


def preflight(file_path: Path) -> dict:
    """Checklist de pre-impressao: alerta apenas, nunca aprovacao automatica."""
    itens, ext = [], file_path.suffix.lower()
    try:
        if ext in (".png", ".jpg", ".jpeg"):
            from PIL import Image

            with Image.open(file_path) as im:
                itens.append(f"Dimensoes: {im.width}x{im.height}px")
                dpi = im.info.get("dpi")
                itens.append(f"DPI declarado: {dpi}" if dpi else "DPI nao informado (verificar 300 na entrega)")
                if im.mode not in ("RGB", "RGBA", "L", "CMYK"):
                    itens.append(f"Modo de cor incomum: {im.mode}")
                else:
                    itens.append(f"Modo de cor: {im.mode} (graficas imprimem em CMYK: converter se RGB)")
        elif ext == ".pdf":
            data = file_path.read_bytes()[:200000]
            itens.append("MediaBox presente" if b"/MediaBox" in data else "MediaBox nao localizado")
            itens.append("Fontes referenciadas" if b"/Font" in data else "Fontes nao referenciadas (verificar incorporacao)")
            itens.append("Sangria nao detectavel automaticamente: verificar manualmente (3mm/5mm)")
        else:
            itens.append("Pre-impressao automatica nao suportada para este formato: conferir manualmente")
    except Exception:  # noqa: BLE001 - arquivo corrompido vira alerta, nao erro 500
        itens.append("Nao foi possivel analisar o arquivo (possivelmente corrompido)")
    return {"itens": itens, "aprovacao_automatica": False}


def validar_arquivo_entrada(file_path: Path, max_mb: int = 25) -> dict:
    ext = file_path.suffix.lower()
    size_bytes = file_path.stat().st_size
    if ext in BLOCKED_EXTENSIONS:
        return {"ok": False, "motivo": "extensao_executavel_bloqueada", "ext": ext}
    if size_bytes > max_mb * 1024 * 1024:
        return {"ok": False, "motivo": "tamanho_excedido", "ext": ext}
    sugestao = categoria_sugerida_por_nome(file_path.name)
    tipo_ok = _tipo_real_ok(file_path, ext)
    return {
        "ok": True,
        "ext": ext,
        "permitida_padrao": ext in ALLOWED_EXTENSIONS,
        "tipo_real_confere": tipo_ok,
        "tamanho_bytes": size_bytes,
        "sha256": calcular_sha256(file_path),
        "categoria_sugerida": sugestao,
        "requer_aprovacao_manual": sugestao == "revisao_manual"
        or ext not in ALLOWED_EXTENSIONS
        or not tipo_ok,
        "preflight": preflight(file_path),
    }


def limpar_nome_seguro(nome: str) -> str:
    base = Path(nome).name
    base = re.sub(r"[^A-Za-z0-9._\- ]+", "_", base).strip()
    return base or "arquivo"
