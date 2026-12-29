"""Triagem MEGACÓPIAS: classifica arquivos de WhatsApp (determinístico local + modelo só p/ ambíguos).

Regras do projeto: custo zero por padrão (modelo desligável via TRIAGEM_USAR_MODELO), nunca apagar/
mover originais (quem arquiva é services.arquivar_apos_aprovacao, após aprovação humana), _PRINT
sempre em revisão manual e texto integral de documentos pessoais nunca é persistido (só sinais).
"""
import json
import re
import shutil
import subprocess
import unicodedata
from datetime import datetime
from pathlib import Path

from django.conf import settings

from apps.core.files_security import extrair_texto_imagem

CATEGORIAS = {"COMPROVANTE_MEGACOPIAS", "LIXO", "IMPRESSAO", "ARTE_PRONTA", "REFERENCIA"}
CATEGORIA_REVISAO = "revisao_manual"

PESSOAL_KW = ["rg", "cpf", "cnh", "passaporte", "carteira de identidade", "comprovante de residencia"]
COMPROVANTE_KW = ["comprovante", "pix", "transferencia", "boleto", "ted", "pagamento efetuado"]
REFERENCIA_KW = ["logotipo", "logo", "instagram", "referencia", "inspiracao", "mockup", "modelo"]
SCREENSHOT_KW = ["screenshot", "captura", "print", "whatsapp", "conversa", "tela"]
IMPRESSAO_KW = {
    "curriculo": "Curriculo", "contrato": "Contrato", "apostila": "Apostila",
    "declaracao": "Declaracao", "requerimento": "Requerimento", "manual": "Manual",
}
ARTE_KW = {
    "cartao": "CartaoVisita", "cartoes": "CartaoVisita", "panfleto": "Panfleto",
    "banner": "Banner", "adesivo": "Adesivo", "cardapio": "Cardapio", "fachada": "Fachada",
    "flyer": "Flyer", "folder": "Folder", "camiseta": "Camiseta", "caneca": "Caneca",
    "cracha": "Cracha", "convite": "Convite", "outdoor": "Outdoor", "lona": "Lona",
}
LEGADO_PARA_ARTE = {
    "cartoes_visita": "CartaoVisita", "banners": "Banner", "adesivos": "Adesivo",
    "canecas": "Caneca", "crachas": "Cracha", "estamparia": "Estamparia", "panfletos": "Panfleto",
}
GENERICOS = {
    "arquivo", "documento", "doc", "img", "image", "imagem", "whatsapp", "print", "screenshot",
    "captura", "final", "editado", "editada", "novo", "nova", "download", "file", "de", "da",
    "do", "dos", "das", "e", "com", "para", "png", "jpg", "jpeg", "pdf", "webp",
}


def _sem_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(texto)) if unicodedata.category(c) != "Mn")


def normalizar_texto(texto: str) -> str:
    return re.sub(r"\s+", " ", _sem_acentos(texto or "")).strip().lower()


def camelizar_tema(texto: str, max_palavras: int = 3) -> str:
    tokens = re.findall(r"[A-Za-z]+", _sem_acentos(texto or ""))
    palavras = [t[0].upper() + t[1:].lower() for t in tokens[:max_palavras]]
    return "".join(palavras) if palavras else "SemIdentificacao"


def _limpar_modelo(texto) -> str:
    return re.sub(r"[^A-Za-z0-9\-]", "", _sem_acentos(str(texto or "")))


def _tema_do_nome(caminho: Path) -> str:
    tokens = [t for t in re.split(r"[_\-\s]+", caminho.stem) if t]
    mantidos = []
    for tok in tokens:
        low = normalizar_texto(tok)
        if re.fullmatch(r"\d{1,4}(-\d{2}){0,2}", tok) or low in GENERICOS or low == "print":
            continue
        if low.endswith("print"):
            continue
        mantidos.append(tok)
    return camelizar_tema(" ".join(mantidos), max_palavras=3)


def extrair_texto_pdf(caminho: Path, max_paginas: int = 5, max_chars: int = 8000) -> str:
    try:
        import pymupdf
    except Exception:  # noqa: BLE001
        return ""
    try:
        doc = pymupdf.open(str(caminho))
    except Exception:  # noqa: BLE001
        return ""
    partes = []
    try:
        for i, page in enumerate(doc):
            if i >= max_paginas:
                break
            partes.append(page.get_text())
            if sum(len(p) for p in partes) >= max_chars:
                break
    except Exception:  # noqa: BLE001
        pass
    finally:
        doc.close()
    return "\n".join(partes)[:max_chars]


def _dimensoes_pdf_mm(caminho: Path):
    try:
        import pymupdf
        doc = pymupdf.open(str(caminho))
        try:
            if len(doc) == 0:
                return None
            r = doc[0].rect
            return (round(r.width * 0.352778), round(r.height * 0.352778))
        finally:
            doc.close()
    except Exception:  # noqa: BLE001
        return None


def _sinais_imagem(caminho: Path):
    out = {"modo": "", "largura": 0, "altura": 0}
    try:
        from PIL import Image
        with Image.open(str(caminho)) as im:
            out.update({"modo": im.mode, "largura": im.width, "altura": im.height})
    except Exception:  # noqa: BLE001
        pass
    return out


def _algum_kw(hay: str, keywords) -> str:
    for kw in keywords:
        if re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", hay):
            return kw
    return ""


def _nomes_megacopias():
    nomes = getattr(settings, "MEGACOPIAS_NOMES", None) or ["MEGACÓPIAS", "MEGACOPIAS", "MEGA CÓPIAS"]
    return [normalizar_texto(n) for n in nomes if n]


def _cliente_correspondente(nome_norm: str, clientes):
    """Match exato (normalizado, como palavra(s) inteiras no nome) -> nome exato da lista."""
    hay = f" {nome_norm} "
    for nome in clientes or []:
        cn = normalizar_texto(nome)
        if cn and f" {cn} " in hay:
            return nome
    return None


def _montar_detalhes(caminho: Path, tipo_kw: str) -> str:
    partes = []
    if tipo_kw:
        partes.append(tipo_kw)
    ext = caminho.suffix.lower()
    if ext == ".pdf":
        dim = _dimensoes_pdf_mm(caminho)
        if dim:
            w, h = dim
            if 200 <= w <= 220 and 287 <= h <= 307:
                partes.append("A4")
            elif 287 <= w <= 307 and 410 <= h <= 430:
                partes.append("A3")
            elif w > 400 or h > 400:
                partes.append("BannerGrande")
    elif ext in (".png", ".jpg", ".jpeg", ".webp"):
        si = _sinais_imagem(caminho)
        if si["modo"] in ("L", "1", "LA"):
            partes.append("PretoEBranco")
        elif si["modo"]:
            partes.append("Colorido")
        if si["largura"] and si["altura"] > 1.7 * si["largura"] and si["largura"] <= 1300:
            partes.append("TelaCelular")
    return "-".join(dict.fromkeys(partes)) or "Geral"


def consultar_modelo_opencode(caminho: Path, lista_clientes, timeout=None):
    """Chama `opencode run --file` e valida o JSON. Qualquer falha -> None (cai em revisão)."""
    timeout = timeout if timeout is not None else int(getattr(settings, "TRIAGEM_TIMEOUT_SEGUNDOS", 120))
    binario = getattr(settings, "OPENCODE_BIN", "") or shutil.which("opencode") or ""
    if not binario:
        padrao = Path.home() / ".opencode" / "bin" / "opencode.exe"
        if padrao.exists():
            binario = str(padrao)
    if not binario:
        return None
    lista_str = ", ".join(lista_clientes or []) or "Nenhum cliente cadastrado ainda."
    prompt = f"""
Você é o assistente de triagem de arquivos da gráfica rápida "MEGACÓPIAS".
Analise o arquivo anexado e responda EXCLUSIVAMENTE com um objeto JSON válido (sem crases, sem markdown e sem texto extra).

LISTA DE CLIENTES JÁ CADASTRADOS: {lista_str}

REGRAS DE CLASSIFICAÇÃO ("categoria"):
1. "COMPROVANTE_MEGACOPIAS": Comprovante de Pix, transferência ou pagamento onde o DESTINATÁRIO / FAVORECIDO seja "MEGACÓPIAS" (ou Megacopias, Mega Copias, CNPJ da empresa).
2. "LIXO": Comprovantes de pagamento para terceiros, boletos alheios apenas para visualização, prints de conversas de WhatsApp, telas de erro, fotos pessoais comuns, fotos de documentos pessoais (RG, CPF, CNH, comprovante de residência) e prints de interface de celular sem arte gráfica.
3. "IMPRESSAO": Documentos de texto, currículos, apostilas, contratos ou boletos em PDF limpo prontos para imprimir.
4. "ARTE_PRONTA": Cartões de visita, panfletos, banners, adesivos, cardápios e artes finalizadas prontas para rodar.
5. "REFERENCIA": Prints de tela ou imagens que contenham logotipos, artes do Instagram, inspirações visuais ou modelos enviados pelo cliente para criar uma arte.

FORMATO OBRIGATÓRIO DE SAÍDA (JSON PURO):
{{"categoria": "IMPRESSAO | ARTE_PRONTA | REFERENCIA | COMPROVANTE_MEGACOPIAS | LIXO", "cliente_existente": "Nome exato da pasta da lista de clientes se corresponder, ou null", "identificador_tema": "NomeDoClienteOuTemaEmCamelCaseSemAcentos", "detalhes_tecnicos": "DetalhesUteis-SeparadosPorHifen-SemAcentos"}}
"""
    try:
        res = subprocess.run(
            [binario, "run", "--file", str(caminho), prompt],
            check=False, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout,
        )
    except Exception:  # noqa: BLE001 - timeout/ausente: quem chama decide o fallback
        return None
    if res.returncode != 0:
        return None
    saida = (res.stdout or "").strip()
    ini, fim = saida.find("{"), saida.rfind("}")
    if ini < 0 or fim <= ini:
        return None
    try:
        dados = json.loads(saida[ini:fim + 1])
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(dados, dict):
        return None
    categoria = str(dados.get("categoria", "")).strip().upper()
    if categoria not in CATEGORIAS:
        return None
    cliente = dados.get("cliente_existente")
    if cliente not in (lista_clientes or []):
        cliente = None
    return {
        "categoria": categoria,
        "cliente_existente": cliente,
        "identificador_tema": camelizar_tema(str(dados.get("identificador_tema") or "")),
        "detalhes_tecnicos": _limpar_modelo(dados.get("detalhes_tecnicos") or "") or "Geral",
    }


def classificar(caminho, info=None, clientes=None, usar_modelo=False):
    caminho = Path(caminho)
    info = info or {}
    clientes = list(clientes or [])
    sinais = []
    nome_norm = normalizar_texto(caminho.name)
    texto = ""
    if caminho.suffix.lower() == ".pdf":
        texto = extrair_texto_pdf(caminho)
        if texto:
            sinais.append("pdf_texto")
    elif caminho.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
        try:
            ocr = (extrair_texto_imagem(caminho) or "")[:4000]
        except Exception:  # noqa: BLE001
            ocr = ""
        if ocr:
            texto = ocr
            sinais.append("ocr")
    hay = f"{nome_norm} {normalizar_texto(texto)}"
    categoria, confianca, motivo, tipo_kw = CATEGORIA_REVISAO, "baixa", "sem sinal suficiente", ""

    kw_pessoal = _algum_kw(hay, PESSOAL_KW)
    kw_comp = _algum_kw(hay, COMPROVANTE_KW)
    cnpj_cfg = re.sub(r"\D", "", str(getattr(settings, "MEGACOPIAS_CNPJ", "") or ""))
    digitos = re.sub(r"\D", "", texto)
    eh_mega_cnpj = bool(cnpj_cfg and cnpj_cfg in digitos)
    eh_mega_nome = any(n in hay for n in _nomes_megacopias())

    if kw_pessoal:
        categoria, confianca, tipo_kw = "LIXO", "media", "DocPessoal"
        motivo = f"documento pessoal/interface: {kw_pessoal}"
        sinais.append(f"pessoal:{kw_pessoal}")
    elif kw_comp and (eh_mega_cnpj or eh_mega_nome):
        categoria = "COMPROVANTE_MEGACOPIAS"
        confianca = "alta" if eh_mega_cnpj else "media"
        tipo_kw = "ComprovantePix"
        motivo = "comprovante a favor da Megacopias (CNPJ)" if eh_mega_cnpj else "comprovante a favor da Megacopias (nome)"
        sinais += [f"comprovante:{kw_comp}", "mega:cnpj" if eh_mega_cnpj else "mega:nome"]
    elif kw_comp:
        categoria, confianca, tipo_kw = "LIXO", ("alta" if texto else "media"), "ComprovanteTerceiros"
        motivo = f"comprovante/boleto sem favorecido Megacopias: {kw_comp}"
        sinais.append(f"comprovante:{kw_comp}")
    else:
        kw_ref = _algum_kw(nome_norm, REFERENCIA_KW)
        # _PRINT final (padrao DD-MM_Cliente_Servico_Medida_PRINT) e flag de producao, nao screenshot.
        nome_sem_print = re.sub(r"_print(?=\.[a-z0-9]+$)", "", nome_norm)
        kw_shot = _algum_kw(nome_sem_print, SCREENSHOT_KW)
        if kw_ref:
            categoria, confianca = "REFERENCIA", "media"
            tipo_kw = "Logo" if "logo" in kw_ref else "ReferenciaVisual"
            motivo = f"referencia visual: {kw_ref}"
            sinais.append(f"referencia:{kw_ref}")
        elif kw_shot:
            categoria, confianca, tipo_kw = "LIXO", "media", "PrintTela"
            motivo = f"print/interface: {kw_shot}"
            sinais.append(f"screenshot:{kw_shot}")
        else:
            achou_imp = next((k for k in IMPRESSAO_KW if _algum_kw(hay, [k])), "")
            if achou_imp:
                categoria, confianca, tipo_kw = "IMPRESSAO", "media", IMPRESSAO_KW[achou_imp]
                motivo = f"documento p/ impressao: {achou_imp}"
                sinais.append(f"impressao:{achou_imp}")
            elif caminho.suffix.lower() == ".pdf" and len(texto) >= 300:
                categoria, confianca, tipo_kw = "IMPRESSAO", "media", "Documento"
                motivo = "PDF de texto pronto p/ impressao"
                sinais.append("pdf_texto_longo")
            else:
                tipo_kw = next((v for k, v in ARTE_KW.items() if _algum_kw(nome_norm, [k])), "")
                if not tipo_kw:
                    tipo_kw = LEGADO_PARA_ARTE.get(info.get("categoria_sugerida", ""), "")
                if tipo_kw:
                    categoria, confianca = "ARTE_PRONTA", "media"
                    motivo = f"arte pronta: {tipo_kw}"
                    sinais.append(f"arte:{tipo_kw}")

    cliente_existente = _cliente_correspondente(nome_norm, clientes)
    if not cliente_existente and info.get("cliente_extraido"):
        cliente_existente = _cliente_correspondente(normalizar_texto(str(info["cliente_extraido"])), clientes)
    if cliente_existente:
        sinais.append("cliente:match_exato")

    modelo_usado = False
    if usar_modelo and categoria == CATEGORIA_REVISAO:
        try:
            res = consultar_modelo_opencode(caminho, clientes)
        except Exception:  # noqa: BLE001 - modelo falhou: fallback silencioso p/ revisao
            res = None
        if isinstance(res, dict) and str(res.get("categoria", "")).upper() in CATEGORIAS:
            res = {**res, "categoria": str(res["categoria"]).upper(),
                   "cliente_existente": res.get("cliente_existente")}
        else:
            res = None
        if res:
            categoria = res["categoria"]
            confianca = "media"
            motivo = "modelo opencode (caso ambiguo)"
            modelo_usado = True
            sinais.append("modelo_opencode")
            if res["cliente_existente"]:
                cliente_existente = res["cliente_existente"]
            tema = res["identificador_tema"]
            detalhes = res["detalhes_tecnicos"]
        else:
            tema = detalhes = ""
    else:
        tema = detalhes = ""

    if not modelo_usado:
        tema = camelizar_tema(cliente_existente) if cliente_existente else _tema_do_nome(caminho)
        detalhes = _montar_detalhes(caminho, tipo_kw)

    estado = "recebido"
    if categoria in ("LIXO", CATEGORIA_REVISAO) or confianca == "baixa" or info.get("is_print") or modelo_usado:
        estado = "revisao_manual"

    return {
        "categoria": categoria,
        "cliente_existente": cliente_existente,
        "identificador_tema": tema or "SemIdentificacao",
        "detalhes_tecnicos": detalhes or "Geral",
        "confianca": confianca,
        "motivo": motivo,
        "sinais": sinais,
        "estado_sugerido": estado,
    }


def montar_nome_sugerido(resultado: dict, caminho) -> str:
    caminho = Path(caminho)
    data = datetime.now().strftime("%d-%m-%Y")
    tema = resultado.get("identificador_tema") or "SemIdentificacao"
    detalhes = resultado.get("detalhes_tecnicos") or "Geral"
    categoria = resultado.get("categoria") or CATEGORIA_REVISAO
    if categoria == "COMPROVANTE_MEGACOPIAS":
        base = f"{tema}_COMPROVANTE-MEGACOPIAS_{data}"
    elif categoria == "LIXO":
        stem = re.sub(r"[^A-Za-z0-9_\-]", "_", _sem_acentos(caminho.stem))[:40]
        base = f"LIXO_{tema}_{detalhes}_{data}_{stem}"
    else:
        base = f"{tema}_{categoria}_{detalhes}_{data}"
    base = re.sub(r"[^A-Za-z0-9_\-]", "_", _sem_acentos(base))[:180]
    return f"{base}{caminho.suffix.lower()}"
