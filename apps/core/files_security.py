"""Seguranca de arquivos recebidos: nunca executar, validar extensao/tamanho, hash SHA-256.

Integracao com o Organizador Grafica v3.2.0 (moldado a CentralGrafica):
- parser da nomenclatura DD-MM_Cliente_Servico_Medida[_PRINT]
- leitura de metadados CDR (ZIP novo + OLE legacy via olefile, opcional)
- OCR opcional via pytesseract/Tesseract (fallback gracioso: sem binario, sem OCR)
- preflight PDF via PyMuPDF (opcional): sangria, CMYK/RGB, fontes, DPI, PDF/X,
  overprint, trapping, cobertura de tinta. Resultado e sempre ALERTA, nunca aprovacao.
"""
import hashlib
import re
import shutil
import unicodedata
import zipfile
from pathlib import Path

BLOCKED_EXTENSIONS = {".exe", ".bat", ".cmd", ".ps1", ".sh", ".msi", ".com", ".scr", ".vbs", ".js"}
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".cdr", ".ai", ".psd", ".svg", ".zip", ".xlsx", ".csv"}
INCOMPLETE_SUFFIXES = {".crdownload", ".part", ".download", ".tmp"}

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
GABARITO_KEYWORDS = {
    "gabarito": "Cartoes_e_Panfletos",
    "molde": "Cartoes_e_Panfletos",
    "faca": "Facas_e_Moldes",
    "calendario": "Cartoes_e_Panfletos",
    "logo": "Vetores_e_Logos",
    "vetor": "Vetores_e_Logos",
    "marca": "Vetores_e_Logos",
}

# Limiares de pre-impressao (mesmos padroes do Organizador v3.2.0; configuraveis via settings/.env)
SANGRIA_MIN_PAPELARIA_MM = 3.0
SANGRIA_MIN_BANNERS_MM = 5.0
COBERTURA_TINTA_MAX = 300.0
_PONTOS_PARA_MM = 0.352778


def _sem_acentos(texto: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", str(texto)) if unicodedata.category(ch) != "Mn"
    ).lower()


def calcular_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def categoria_sugerida_por_nome(nome: str) -> str:
    low = _sem_acentos(nome)
    for k, cat in KEYWORDS.items():
        if _sem_acentos(k) in low:
            return cat
    return "revisao_manual"


def parsear_info_nome(filename: str, sufixo_print: str = "_PRINT") -> dict:
    """Portado do Organizador: DD-MM_Cliente_Servico_Medida[_PRINT].ext
    (data tambem aceita AAAA-MM-DD)."""
    stem = Path(filename).stem
    info = {"cliente": None, "servico": None, "medida": None, "data": None,
            "is_print": sufixo_print in stem}
    m = re.search(r"\d{4}-\d{2}-\d{2}|\d{2}-\d{2}", stem)
    if m:
        info["data"] = m.group(0)
    for parte in re.split(r"[_\s]+", stem):
        low = parte.lower()
        if re.fullmatch(r"\d+x\d+(mm|cm)?", low) and not info["medida"]:
            info["medida"] = parte
        elif len(parte) > 2 and not parte.isdigit() and low.strip("._-") not in (
            "print", "final", "cdr", "pdf", "ai", "psd", info["data"] or "") \
                and not re.fullmatch(r"v\d+", low) and not re.fullmatch(r"\d{2}-\d{2}", low) \
                and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", low):
            if info["cliente"] is None:
                info["cliente"] = parte.capitalize()
            elif info["servico"] is None:
                info["servico"] = parte.capitalize()
    return info


def identificar_gabarito_asset(filename: str) -> str | None:
    nome = _sem_acentos(filename)
    for palavra, cat in GABARITO_KEYWORDS.items():
        if _sem_acentos(palavra) in nome:
            return cat
    return None


def extrair_cliente_de_metadados_cdr(file_path: Path) -> str | None:
    """CDR novo (ZIP/XML) primeiro; CDR legacy (OLE) se olefile disponivel."""
    if file_path.suffix.lower() != ".cdr":
        return None
    try:
        if zipfile.is_zipfile(file_path):
            with zipfile.ZipFile(file_path) as zf:
                for name in zf.namelist():
                    if name.lower().endswith(".xml"):
                        try:
                            conteudo = zf.read(name).decode("utf-8", errors="ignore")
                        except Exception:  # noqa: BLE001
                            continue
                        m = re.search(r"<dc:creator>([^<]+)</dc:creator>", conteudo, re.IGNORECASE)
                        if m:
                            return m.group(1).strip()
                        m = re.search(r'<meta name="author" content="([^"]+)"', conteudo, re.IGNORECASE)
                        if m:
                            return m.group(1).strip()
    except Exception:  # noqa: BLE001
        pass
    try:
        import olefile  # opcional

        if olefile.isOleFile(str(file_path)):
            ole = olefile.OleFileIO(str(file_path))
            try:
                meta = ole.get_metadata()
                if meta and meta.author:
                    return str(meta.author).strip()
            finally:
                ole.close()
    except Exception:  # noqa: BLE001
        pass
    return None


def extrair_texto_imagem(file_path: Path) -> str:
    """OCR opcional/gracioso: sem pytesseract ou sem binario Tesseract, retorna ''."""
    try:
        from django.conf import settings as _dj_settings

        binario = getattr(_dj_settings, "TESSERACT_BIN", "") or shutil.which("tesseract")
        if not binario:
            return ""
        import pytesseract  # opcional
        if Path(binario).exists():
            pytesseract.pytesseract.tesseract_cmd = str(binario)
        from PIL import Image

        with Image.open(file_path) as im:
            return pytesseract.image_to_string(im, lang="por") or ""
    except Exception:  # noqa: BLE001
        return ""


def _tipo_real_ok(file_path: Path, ext: str) -> bool:
    assinaturas = MAGIC.get(ext)
    if not assinaturas:
        return True
    with open(file_path, "rb") as f:
        head = f.read(16)
    return any(head.startswith(sig) for sig in assinaturas)


def _limiar_sangria_mm(nome: str) -> float:
    low = _sem_acentos(nome)
    return SANGRIA_MIN_BANNERS_MM if any(k in low for k in ("banner", "fachada", "lona", "outdoor")) \
        else SANGRIA_MIN_PAPELARIA_MM


def preflight_pdf(file_path: Path) -> dict | None:
    """Pre-impressao via PyMuPDF (portado de validar_prepress.py). None se indisponivel/corrompido."""
    try:
        import pymupdf as fitz
    except Exception:  # noqa: BLE001
        return None
    try:
        from django.conf import settings

        sangria_min = float(getattr(settings, "PREPRESS_SANGRIA_PAPELARIA_MM", SANGRIA_MIN_PAPELARIA_MM))
        sangria_banner = float(getattr(settings, "PREPRESS_SANGRIA_BANNERS_MM", SANGRIA_MIN_BANNERS_MM))
        cobertura_max = float(getattr(settings, "PREPRESS_COBERTURA_MAX", COBERTURA_TINTA_MAX))
    except Exception:  # noqa: BLE001
        sangria_min, sangria_banner, cobertura_max = SANGRIA_MIN_PAPELARIA_MM, SANGRIA_MIN_BANNERS_MM, COBERTURA_TINTA_MAX
    limiar = sangria_banner if "banner" in _sem_acentos(file_path.name) or "fachada" in _sem_acentos(file_path.name) else sangria_min
    doc = fitz.open(str(file_path))
    try:
        if len(doc) == 0:
            return {"alertas": ["PDF vazio"], "erros": ["PDF vazio"]}
        page = doc[0]
        media, bleed = page.mediabox, page.bleedbox
        w_mm, h_mm = media.width * _PONTOS_PARA_MM, media.height * _PONTOS_PARA_MM
        alertas: list[str] = []
        tem_sangria = bleed is not None and (bleed.width, bleed.height) != (media.width, media.height)
        sangria = (0.0, 0.0)
        if tem_sangria:
            sangria = (round((bleed.width - media.width) * _PONTOS_PARA_MM / 2, 1),
                       round((bleed.height - media.height) * _PONTOS_PARA_MM / 2, 1))
            if min(sangria) < limiar:
                alertas.append(f"Sangria insuficiente: {sangria[0]}x{sangria[1]}mm (min: {limiar:g}mm)")
        else:
            alertas.append("Sem sangria definida (bleed box ausente)")
        # Overprint (opacity < 1) / trapping (TrapNet)
        overprint = False
        for d in page.get_drawings():
            if d.get("fill_op", 1) < 1 or d.get("stroke_op", 1) < 1:
                overprint = True
                break
        if overprint:
            alertas.append("Overprint detectado em objeto grafico (opacity < 1)")
        trapping = False
        annots = page.annots()
        if annots:
            for a in annots:
                if a.type[0] == 10:
                    trapping = True
                    alertas.append("Trapping (TrapNet) detectado")
                    break
        # Cobertura de tinta (amostragem CMYK)
        cobertura_total = 0.0
        try:
            pix = page.get_pixmap(matrix=fitz.Matrix(0.5, 0.5), colorspace=fitz.csCMYK, alpha=False)
            if pix.n >= 4:
                data, step = pix.samples, max(4, (len(pix.samples) // 40000) * 4)
                vals = [data[i] for i in range(0, len(data) - 3, step)]
                if vals:
                    canais = [vals[i % 4::4] for i in range(4)]
                    cobertura_total = round(sum(sum(c) / max(len(c), 1) / 2.55 for c in canais), 1)
                    # Media da soma CMYK por pixel ~= total medio (comparavel ao limiar 300%)
                    if cobertura_total > cobertura_max:
                        alertas.append(f"Cobertura de tinta alta: ~{cobertura_total}% (max {cobertura_max:g}%)")
        except Exception:  # noqa: BLE001
            pass
        # Imagens: espaco de cor + DPI
        espaco, dpis = "DESCONHECIDO", []
        for img in page.get_images(full=True):
            try:
                pix = fitz.Pixmap(doc, img[0])
            except Exception:  # noqa: BLE001
                continue
            espaco = "CMYK" if pix.n >= 4 else "RGB"
            if espaco == "RGB":
                alertas.append("Imagem RGB detectada (deveria ser CMYK para impressao)")
            dpi_x = round(72 * pix.width / (media.width / 72)) if media.width else 0
            dpi_y = round(72 * pix.height / (media.height / 72)) if media.height else 0
            dpis.append((dpi_x, dpi_y))
            dpi_min = 72 if max(w_mm, h_mm) > 3000 else 150 if max(w_mm, h_mm) > 1000 else 300
            if dpi_x < dpi_min or dpi_y < dpi_min:
                alertas.append(f"DPI baixo: {dpi_x}x{dpi_y} (min recomendado: {dpi_min} para este tamanho)")
        # Fontes nao convertidas
        fontes = []
        for font in page.get_fonts():
            if font[3] in ("Type0", "Type1", "TrueType", "CIDFontType0", "CIDFontType2"):
                fontes.append(f"{font[2]} ({font[3]})")
                alertas.append(f"Fonte nao convertida em curvas: {font[2]}")
        # PDF/X via OutputIntent
        pdfx = False
        try:
            for intent in doc.output_intents() or []:
                if "PDF/X" in str(intent) or "PDFX" in str(intent).upper():
                    pdfx = True
                    break
        except Exception:  # noqa: BLE001
            pass
        if not pdfx:
            alertas.append("Sem output intent (PDF/X nao confirmado)")
        return {
            "alertas": alertas, "erros": [],
            "dimensoes_mm": (round(w_mm, 1), round(h_mm, 1)),
            "tem_sangria": tem_sangria, "sangria_mm": sangria, "sangria_min_mm": limiar,
            "espaco_cor": espaco, "fontes_nao_curvas": fontes, "dpi_imagens": dpis,
            "pdfx": pdfx, "overprint": overprint, "trapping": trapping,
            "cobertura_tinta_total": cobertura_total,
        }
    finally:
        doc.close()


def preflight(file_path: Path) -> dict:
    """Checklist de pre-impressao: alerta apenas, nunca aprovacao automatica."""
    itens, ext = [], file_path.suffix.lower()
    detalhe = None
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
                texto_ocr = extrair_texto_imagem(file_path)
                if texto_ocr.strip():
                    itens.append(f"OCR (Tesseract): {texto_ocr.strip()[:120]}")
                    detalhe = {"ocr_texto": texto_ocr.strip()[:500]}
        elif ext == ".pdf":
            detalhe = preflight_pdf(file_path)
            if detalhe:
                itens.append(
                    f"Dimensoes: {detalhe['dimensoes_mm'][0]}x{detalhe['dimensoes_mm'][1]}mm | "
                    f"sangria: {detalhe['sangria_mm'][0]}x{detalhe['sangria_mm'][1]}mm | cor: {detalhe['espaco_cor']}"
                )
                itens.extend(detalhe["alertas"])
            else:
                data = file_path.read_bytes()[:200000]
                itens.append("MediaBox presente" if b"/MediaBox" in data else "MediaBox nao localizado")
                itens.append("Fontes referenciadas" if b"/Font" in data else "Fontes nao referenciadas (verificar incorporacao)")
                itens.append("PyMuPDF indisponivel ou PDF nao analisavel: verificar manualmente (3mm/5mm)")
        else:
            itens.append("Pre-impressao automatica nao suportada para este formato: conferir manualmente")
    except Exception:  # noqa: BLE001 - arquivo corrompido vira alerta, nao erro 500
        itens.append("Nao foi possivel analisar o arquivo (possivelmente corrompido)")
    return {"itens": itens, "aprovacao_automatica": False, "detalhe": detalhe}


def validar_arquivo_entrada(file_path: Path, max_mb: int = 25) -> dict:
    ext = file_path.suffix.lower()
    size_bytes = file_path.stat().st_size
    if ext in BLOCKED_EXTENSIONS:
        return {"ok": False, "motivo": "extensao_executavel_bloqueada", "ext": ext}
    if size_bytes > max_mb * 1024 * 1024:
        return {"ok": False, "motivo": "tamanho_excedido", "ext": ext}
    gabarito = identificar_gabarito_asset(file_path.name)
    sugestao = gabarito or categoria_sugerida_por_nome(file_path.name)
    tipo_ok = _tipo_real_ok(file_path, ext)
    info_nome = parsear_info_nome(file_path.name)
    cliente_extraido = info_nome["cliente"]
    if ext == ".cdr":
        cliente_cdr = extrair_cliente_de_metadados_cdr(file_path)
        if cliente_cdr:
            cliente_extraido = cliente_cdr
    is_print = bool(info_nome["is_print"])
    return {
        "ok": True,
        "ext": ext,
        "permitida_padrao": ext in ALLOWED_EXTENSIONS,
        "tipo_real_confere": tipo_ok,
        "tamanho_bytes": size_bytes,
        "sha256": calcular_sha256(file_path),
        "categoria_sugerida": sugestao,
        "gabarito": gabarito,
        "info_nome": info_nome,
        "cliente_extraido": cliente_extraido,
        "servico_extraido": info_nome["servico"],
        "medida_extraida": info_nome["medida"],
        "is_print": is_print,
        "requer_aprovacao_manual": sugestao == "revisao_manual"
        or ext not in ALLOWED_EXTENSIONS
        or not tipo_ok
        or is_print,  # _PRINT so vai para conferencia humana, nunca automatica
        "preflight": preflight(file_path),
    }


def limpar_nome_seguro(nome: str) -> str:
    base = Path(nome).name
    base = re.sub(r"[^A-Za-z0-9._\- ]+", "_", base).strip()
    return base or "arquivo"
