"""IA assistiva DETERMINISTICA (stub). Nunca calcula preco final, aprova, paga, libera ou envia.
Interface preparada para Ollama local opcional (AI_PROVIDER=ollama) — desligada por padrao."""
import re
import unicodedata

from django.conf import settings


def _sem_acentos(texto: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", texto) if unicodedata.category(ch) != "Mn"
    ).lower()


# Chaves normalizadas (sem acento); variantes no plural incluidas. Ordem: mais especificas primeiro.
KEYWORDS_PRODUTO = [
    "cartoes de visita", "cartao de visita", "banners", "banner", "canecas", "caneca",
    "crachas", "cracha", "adesivos", "adesivo", "panfletos", "panfleto", "folders", "folder",
    "camisetas", "camiseta", "moletoms", "moletom", "fachadas", "fachada",
]
PRODUTO_DISPLAY = {
    "cartoes de visita": "Cartao de Visita", "cartao de visita": "Cartao de Visita",
    "banners": "Banner", "banner": "Banner", "canecas": "Caneca", "caneca": "Caneca",
    "crachas": "Cracha", "cracha": "Cracha", "adesivos": "Adesivo", "adesivo": "Adesivo",
    "panfletos": "Panfleto", "panfleto": "Panfleto", "folders": "Folder", "folder": "Folder",
    "camisetas": "Camiseta", "camiseta": "Camiseta", "moletoms": "Moletom", "moletom": "Moletom",
    "fachadas": "Fachada", "fachada": "Fachada",
}


def _extrair_quantidade(texto: str) -> str:
    low = _sem_acentos(texto)
    # 1) numero seguido de unidade/produto: "1000 cartoes", "24 canecas", "50 unidades"
    m = re.search(
        r"(\d{1,6})\s*(unidades|unid|un|pecas|canecas?|cartoes|cracha?s?|banners?"
        r"|panfletos?|adesivos?|camisetas?|moletoms?|folders?)\b",
        low,
    )
    if m:
        return m.group(0)
    # 2) numero solto que NAO faca parte de uma medida (ex.: "90x120cm" nao e quantidade;
    #    exclui digitos adjacentes a 'x' dos dois lados)
    m = re.search(r"(?<![\dXx])(\d{1,6})(?![\dXx])", low)
    return m.group(1) if m else ""


def _extrair_medida(texto: str) -> str:
    m = re.search(r"(\d+(?:[.,]\d+)?\s*x\s*\d+(?:[.,]\d+)?\s*(cm|mm|m)?)", texto.lower())
    return m.group(1) if m else ""


def analisar_solicitacao(texto: str) -> dict:
    """Extrai campos de um texto colado do WhatsApp. Retorna tambem checklist de faltantes."""
    # Remove marcador de teste (ex.: "TESTE FICTICIO 1:") para nao virar quantidade falsa.
    texto_limpo = re.sub(r"^\s*teste\s+ficticio\s*\d+\s*:\s*", "", texto, flags=re.IGNORECASE)
    low = texto_limpo.lower()
    low_norm = _sem_acentos(texto_limpo)
    produto = next((k for k in KEYWORDS_PRODUTO if k in low_norm), "")
    quantidade = _extrair_quantidade(texto_limpo)
    medida = _extrair_medida(texto_limpo)
    prazo = ""
    for padrao in (r"para\s+(amanhã|amanha|hoje|sexta|segunda|terça|terca|quarta|quinta|sábado|sabado|domingo)[^.,\n]*",
                   r"prazo[^.,\n]*", r"entrega[^.,\n]*"):
        m = re.search(padrao, low)
        if m:
            prazo = m.group(0).strip()
            break
    faltantes = []
    if not produto:
        faltantes.append("Produto/serviço não identificado")
    if not quantidade:
        faltantes.append("Quantidade não informada")
    if produto in ("banner", "banners", "fachada", "fachadas") and not medida:
        faltantes.append("Medidas (ex.: 90x120cm) não informadas")
    if not prazo:
        faltantes.append("Prazo desejado não informado")
    if produto in ("cartao de visita", "cartoes de visita") and not any(
        s in low_norm for s in ("frente e verso", "so frente", "so verso")):
        faltantes.append("Confirmar frente/verso e papel/acabamento")
    return {
        "produto": PRODUTO_DISPLAY.get(produto, produto.title()) if produto else "",
        "quantidade": quantidade,
        "medida": medida,
        "prazo_mencionado": prazo,
        "faltantes": faltantes,
    }


def gerar_rascunho_whatsapp(extrahido: dict, nome_cliente: str = "") -> dict:
    saudacao = f"Olá, {nome_cliente}! " if nome_cliente else "Olá! "
    partes = [f"{saudacao}Recebemos sua solicitação"]
    detalhes = [d for d in (extrahido.get("produto", ""), extrahido.get("quantidade", ""), extrahido.get("medida", "")) if d]
    if detalhes:
        partes.append(" (" + ", ".join(detalhes) + ")")
    partes.append(".")
    if extrahido.get("faltantes"):
        partes.append(" Para preparar o orçamento, você pode confirmar: " + "; ".join(extrahido["faltantes"]) + "?")
    partes.append(" Assim que confirmarmos, enviamos o valor e o prazo. Obrigado!")
    return {
        "modo": "revisao_humana_obrigatoria",
        "envio_automatico": False,
        "rascunho_whatsapp": "".join(partes),
        "faltantes": extrahido.get("faltantes", []),
    }


def sugerir_servico_complementar(historico_produtos: list[str]) -> list[dict]:
    """Sugestoes SEMPRE com motivo/evidencia; nunca envia oferta automaticamente."""
    mapa = {
        "cartoes_visita": ("banner", "cliente já comprou cartões de visita em pedidos anteriores"),
        "canecas": ("camiseta", "cliente já comprou canecas personalizadas em pedidos anteriores"),
        "banners": ("fachada", "cliente já comprou banners; fachada costuma acompanhar a mesma identidade"),
        "crachas": ("adesivo", "cliente já comprou crachás; adesivos de identificação são complemento comum"),
    }
    sugestoes = []
    for cat, (servico, motivo) in mapa.items():
        if cat in historico_produtos:
            sugestoes.append({"servico_sugerido": servico, "motivo": motivo})
    return sugestoes


def chamar_ollama(prompt: str) -> str | None:
    """Opcional e desligado por padrao. Falha silenciosa -> sistema segue com o stub."""
    if getattr(settings, "AI_PROVIDER", "stub") != "ollama":
        return None
    try:
        import json as _json
        import urllib.request

        payload = _json.dumps({"model": settings.OLLAMA_MODEL, "stream": False, "prompt": prompt}).encode()
        req = urllib.request.Request(
            f"{settings.OLLAMA_URL}/api/generate", data=payload,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            return _json.loads(resp.read()).get("response", "")
    except Exception:  # noqa: BLE001
        return None
