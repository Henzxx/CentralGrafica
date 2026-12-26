"""Agente operacional do dashboard (MVP1): texto + anexos -> sugestão revisável -> OS rascunho.

Determinístico e sem rede: usa o parser existente (`analisar_solicitacao`) e regras
locais. NUNCA calcula preço final (valor é o digitado pelo usuário), aprova orçamento,
confirma pagamento, libera produção ou apaga/move arquivo original. A criação da OS
só acontece na confirmação humana explícita (`criar_os_rascunho`).
"""
import re
import shutil
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.agenda.models import Client, normalizar_telefone
from apps.arquivos.models import FileAsset
from apps.arquivos.services import criar_asset_de_arquivo
from apps.comercial.models import Order, OrderItem, Product
from apps.core.ai_stub import _sem_acentos, analisar_solicitacao
from apps.core.files_security import BLOCKED_EXTENSIONS, limpar_nome_seguro

_SLUG_POR_PRODUTO = {
    "cartao de visita": "cartoes_visita",
    "banner": "banners",
    "caneca": "canecas",
    "cracha": "crachas",
    "adesivo": "adesivos",
    "panfleto": "panfletos",
    "folder": "panfletos",
    "camiseta": "estamparia",
    "moletom": "estamparia",
    "fachada": "banners",
}
_DIAS_SEMANA = {
    "segunda": 0, "terca": 1, "quarta": 2, "quinta": 3,
    "sexta": 4, "sabado": 5, "domingo": 6,
}


def _decimal_pt(valor: str) -> Decimal | None:
    """Converte '1.200,00', '350,00', '350.00' ou '1200' para Decimal. None se inválido."""
    s = re.sub(r"[^\d.,]", "", valor or "")
    if not s:
        return None
    try:
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            s = s.replace(".", "")
        return Decimal(s)
    except InvalidOperation:
        return None


def extrair_valor_informado(texto: str) -> Decimal | None:
    """Valor digitado pelo usuário (R$ / 'valor' / 'reais'). Nunca é cálculo da IA."""
    padroes = (
        r"r\$\s*(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)",
        r"valor(?:\s+total)?\s*(?:de\s*)?(?:r\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)",
        r"(\d+(?:[.,]\d{1,2})?)\s*reais",
    )
    for padrao in padroes:
        m = re.search(padrao, texto or "", flags=re.IGNORECASE)
        if m:
            valor = _decimal_pt(m.group(1))
            if valor is not None and valor > 0:
                return valor.quantize(Decimal("0.01"))
    return None


def parse_valor_campo(valor: str) -> Decimal | None:
    parsed = _decimal_pt(valor or "")
    if parsed is None or parsed <= 0:
        return None
    return parsed.quantize(Decimal("0.01"))


def extrair_telefone(texto: str) -> str:
    for m in re.finditer(r"\(?\d{2}\)?[\s.\-]?\d{4,5}[\s.\-]?\d{4}", texto or ""):
        digitos = normalizar_telefone(m.group(0))
        if len(digitos) in (10, 11) and not digitos.startswith("00"):
            return digitos
    return ""


def interpretar_prazo(texto: str, hoje: date | None = None) -> date | None:
    """'hoje', 'amanhã', dia da semana ('sexta') ou data DD/MM. None se não interpretou."""
    hoje = hoje or timezone.localdate()
    low = _sem_acentos(texto or "")
    if re.search(r"\bhoje\b", low):
        return hoje
    if re.search(r"\bamanha\b", low):
        return hoje + timedelta(days=1)
    m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", low)
    if m:
        ano = int(m.group(3)) if m.group(3) else hoje.year
        if ano < 100:
            ano += 2000
        try:
            candidata = date(ano, int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
        return candidata if candidata >= hoje else date(ano + 1, int(m.group(2)), int(m.group(1)))
    achados = [(m.start(), _DIAS_SEMANA[m.group(1)])
               for m in re.finditer(r"\b(segunda|terca|quarta|quinta|sexta|sabado|domingo)\b", low)
               if m.group(1) in _DIAS_SEMANA]
    if not achados:
        return None
    alvo = min(achados)[1]
    delta = (alvo - hoje.weekday()) % 7  # mesmo dia da semana = hoje
    return hoje + timedelta(days=delta)


def casar_cliente(texto: str, telefone: str = ""):
    """Retorna (cliente|None, motivo, ambiguos). Telefone tem precedência sobre o nome."""
    ativos = Client.objects.filter(ativo=True)
    if telefone:
        por_tel = list(ativos.filter(telefone_normalizado=telefone))
        if len(por_tel) == 1:
            return por_tel[0], "cliente casado pelo telefone informado", []
        if len(por_tel) > 1:
            return None, "telefone pertence a mais de um cliente", por_tel
    low = _sem_acentos(texto or "")
    casados = {}
    for cliente in ativos:
        chave = _sem_acentos(cliente.nome).strip()
        if len(chave) >= 3 and chave in low:
            casados.setdefault(chave, []).append(cliente)
    if len(casados) == 1:
        lista = next(iter(casados.values()))
        if len(lista) == 1:
            return lista[0], "cliente casado pelo nome no texto", []
        return None, "nome do cliente é ambíguo (homônimos)", lista
    if len(casados) > 1:
        return None, "mais de um cliente citado no texto", [c for v in casados.values() for c in v]
    return None, "cliente não identificado no texto", []


def casar_produto(produto: str, categoria_arquivo: str = "") -> Product | None:
    ativos = Product.objects.filter(ativo=True)
    if produto:
        achado = ativos.filter(nome__iexact=produto).first() or ativos.filter(nome__icontains=produto).first()
        if achado:
            return achado
    slug = _SLUG_POR_PRODUTO.get(_sem_acentos(produto or "").strip())
    for criterio in (slug, categoria_arquivo):
        if criterio and criterio != "revisao_manual":
            achado = ativos.filter(categoria__iexact=criterio).order_by("nome").first()
            if achado:
                return achado
    return None


def _slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", _sem_acentos(texto or "").strip()).strip("_")


def nome_sugerido(hoje: date, cliente_nome: str, servico: str, medida: str, nome_original: str) -> str:
    """Padrão oficial: AAAA-MM-DD_CLIENTE_SERVICO_MEDIDA[_PRINT].ext (maiúsculas, sem acentos)."""
    ext = Path(nome_original).suffix.lower()
    partes = [hoje.strftime("%Y-%m-%d"), (_slug(cliente_nome) or "cliente").upper(),
              (_slug(servico) or "servico").upper(), _slug(medida).upper()]
    nome = "_".join(p for p in partes if p)
    if "_PRINT" in Path(nome_original).stem.upper():
        nome += "_PRINT"
    return limpar_nome_seguro(nome + ext)


def _medida_de(texto: str) -> str:
    m = re.search(r"\d+(?:[.,]\d+)?\s*x\s*\d+(?:[.,]\d+)?\s*(?:cm|mm|m)?", (texto or "").lower())
    return re.sub(r"\s+", "", m.group(0)) if m else ""


def salvar_upload_seguro(upload, destino_dir: Path) -> Path:
    destino_dir.mkdir(parents=True, exist_ok=True)
    destino = destino_dir / limpar_nome_seguro(upload.name)
    contador = 1
    while destino.exists():  # nunca sobrescrever original do cliente
        contador += 1
        destino = destino_dir / f"{destino.stem}__v{contador}{destino.suffix}"
    with open(destino, "wb") as f:
        f.writelines(upload.chunks())
    return destino


def receber_uploads(uploads) -> tuple[list[FileAsset], list[dict]]:
    """Ingere anexos pelo pipeline seguro existente. Retorna (assets, problemas)."""
    assets, problemas = [], []
    destino_dir = settings.INTAKE_DIR / "uploads"
    for upload in uploads or []:
        if not upload:
            continue
        # Pré-checagem antes de gravar qualquer byte: executável/tamanho não toca o disco.
        if Path(upload.name).suffix.lower() in BLOCKED_EXTENSIONS:
            problemas.append({"nome": upload.name, "motivo": "extensao_executavel_bloqueada"})
            continue
        if getattr(upload, "size", 0) and upload.size > settings.MAX_UPLOAD_MB * 1024 * 1024:
            problemas.append({"nome": upload.name, "motivo": "tamanho_excedido"})
            continue
        caminho = salvar_upload_seguro(upload, destino_dir)
        res = criar_asset_de_arquivo(caminho, settings.MAX_UPLOAD_MB)
        if res["status"] == "rejeitado":
            problemas.append({"nome": upload.name, "motivo": res.get("motivo", "rejeitado")})
            continue
        asset = FileAsset.objects.filter(pk=res.get("asset_id")).first()
        if asset:
            assets.append(asset)
    return assets, problemas


def montar_sugestao(texto: str, assets: list[FileAsset], hoje: date | None = None) -> dict:
    hoje = hoje or timezone.localdate()
    extraido = analisar_solicitacao(texto or "")
    valor = extrair_valor_informado(texto or "")
    telefone = extrair_telefone(texto or "")
    prazo = interpretar_prazo(texto or "", hoje)
    cliente, motivo_cliente, ambiguos = casar_cliente(texto or "", telefone)
    categoria_arquivo = assets[0].categoria_sugerida if assets else ""
    produto = casar_produto(extraido.get("produto", ""), categoria_arquivo)
    slug = _SLUG_POR_PRODUTO.get(_sem_acentos(extraido.get("produto", "")).strip(), "")
    categoria = slug or (categoria_arquivo if categoria_arquivo != "revisao_manual" else "")

    m_qtd = re.match(r"\s*(\d+)", extraido.get("quantidade", ""))
    quantidade = int(m_qtd.group(1)) if m_qtd else 1

    faltantes = list(extraido.get("faltantes", []))
    if not cliente:
        faltantes.append(f"Cliente não confirmado: {motivo_cliente} — selecione ou informe o nome")
    if valor is None:
        faltantes.append("Valor não informado (digite o valor combinado; a IA não calcula preço final)")
    if prazo is None:
        faltantes.append("Prazo não interpretado (informe a data de entrega)")
    if extraido.get("produto") and not produto:
        faltantes.append("Produto/serviço fora do catálogo — confira a descrição")
    if extraido.get("produto") and not extraido.get("medida") and categoria in ("banners",):
        pass  # já sinalizado pelo parser

    nome_cliente = str(cliente) if cliente else ""
    servico = extraido.get("produto", "") or (str(produto) if produto else "")
    medida = extraido.get("medida", "")
    arquivos_info = []
    for asset in assets:
        alertas = list((asset.preflight or {}).get("itens", []))
        if (asset.info_extraida or {}).get("is_print"):
            alertas.append("Arquivo _PRINT: conferir manualmente antes de imprimir")
        arquivos_info.append({
            "asset": asset,
            "nome_sugerido": nome_sugerido(hoje, nome_cliente, servico, medida, asset.nome_original),
            "alertas": alertas,
            "ja_vinculado": asset.pedido_id is not None,
        })

    return {
        "texto": texto or "",
        "extraido": extraido,
        "cliente": cliente,
        "cliente_ambiguos": ambiguos,
        "motivo_cliente": motivo_cliente,
        "cliente_nome_sugerido": nome_cliente,
        "telefone_sugerido": telefone,
        "produto": produto,
        "servico_sugerido": servico,
        "categoria_sugerida": categoria,
        "quantidade_sugerida": quantidade,
        "medida_sugerida": medida,
        "valor_informado": valor,
        "prazo_sugerido": prazo,
        "faltantes": faltantes,
        "arquivos": arquivos_info,
    }


def criar_os_rascunho(*, cliente=None, cliente_nome="", cliente_telefone="", produto=None,
                      descricao="", categoria="", quantidade=1, especificacoes="",
                      valor_total=None, prazo=None, texto_origem="",
                      asset_ids=(), perfil_nome="") -> tuple[Order, list[FileAsset], list[dict], bool]:
    """Cria Order+OrderItem em RASCUNHO (sem aprovação/sinal) e vincula arquivos escolhidos.

    O valor é o digitado pelo usuário (total dividido pela quantidade só para preencher
    o preço unitário do item). Arquivos já vinculados a outro pedido nunca são roubados.
    Retorna (pedido, vinculados, ignorados, cliente_criado).
    """
    descricao = (descricao or "").strip()
    if not descricao and produto:
        descricao = str(produto)
    if not descricao:
        raise ValueError("Informe a descrição do serviço.")
    try:
        quantidade = int(quantidade)
    except (TypeError, ValueError):
        raise ValueError("Quantidade inválida.")
    if quantidade < 1:
        raise ValueError("Quantidade deve ser no mínimo 1.")
    if quantidade > 999_999_999:
        raise ValueError("Quantidade acima do limite aceito.")

    cliente_criado = False
    with transaction.atomic():
        if cliente is None:
            nome = (cliente_nome or "").strip()
            tel_norm = normalizar_telefone(cliente_telefone or "")
            if tel_norm:
                por_tel = list(Client.objects.filter(telefone_normalizado=tel_norm, ativo=True))
                if len(por_tel) == 1:
                    cliente = por_tel[0]
                elif len(por_tel) > 1 and nome:
                    cliente = next((c for c in por_tel
                                    if _sem_acentos(c.nome) == _sem_acentos(nome)), None)
            if cliente is None:
                if not nome:
                    raise ValueError("Selecione um cliente ou informe o nome do cliente novo.")
                cliente = Client.objects.create(nome=nome[:160],
                                                telefone=(cliente_telefone or "")[:32])
                cliente_criado = True

        prazo_dt = None
        if prazo:
            prazo_dt = timezone.make_aware(datetime.combine(prazo, time(18, 0)))
        pedido = Order.objects.create(cliente=cliente, prazo_prometido=prazo_dt)
        assert pedido.status == "rascunho" and not pedido.aprovacao_registrada \
            and not pedido.sinal_confirmado  # invariante: agente nunca aprova/paga/libera

        preco_unitario = Decimal("0.00")
        if valor_total:
            preco_unitario = (Decimal(valor_total) / Decimal(quantidade)).quantize(Decimal("0.01"))
        obs = especificacoes or ""
        OrderItem.objects.create(
            pedido=pedido, produto=produto, descricao=descricao[:200],
            categoria=(categoria or "")[:80], quantidade=quantidade,
            preco_unitario=preco_unitario,
        )

        vinculados, ignorados = [], []
        ids_limpos = [int(a) for a in (asset_ids or ()) if str(a).strip().isdigit()]
        for asset in FileAsset.objects.select_for_update().filter(pk__in=ids_limpos):
            if asset.cliente_id is not None and asset.cliente_id != cliente.pk:
                ignorados.append({"nome": asset.nome_original,
                                  "motivo": "arquivo pertence a outro cliente"})
                continue
            if asset.pedido_id is not None:
                ignorados.append({"nome": asset.nome_original,
                                  "motivo": f"já vinculado ao pedido #{asset.pedido_id}"})
                continue
            info = dict(asset.info_extraida or {})
            nome_padrao = nome_sugerido(timezone.localdate(), str(cliente), descricao,
                                        _medida_de(obs) or _medida_de(texto_origem),
                                        asset.nome_original)
            # Organização: COPIA versionada para organizados/ com o nome padronizado.
            # O original nunca é movido/renomeado/sobrescrito.
            caminho_organizado = ""
            try:
                origem = Path(asset.caminho)
                if origem.is_file():
                    destino_dir = settings.INTAKE_DIR / "organizados"
                    destino_dir.mkdir(parents=True, exist_ok=True)
                    destino = destino_dir / nome_padrao
                    contador = 1
                    while destino.exists():
                        contador += 1
                        destino = destino_dir / f"{destino.stem}__v{contador}{destino.suffix}"
                    shutil.copy2(origem, destino)
                    caminho_organizado = str(destino)
            except OSError:
                caminho_organizado = ""
            info["agente"] = {
                "texto_origem": (texto_origem or "")[:500],
                "valor_informado": str(valor_total) if valor_total else "",
                "nome_sugerido": nome_padrao,
                "nome_organizado": Path(caminho_organizado).name if caminho_organizado else "",
                "caminho_organizado": caminho_organizado,
                "observacoes": obs[:300],
            }
            asset.info_extraida = info
            asset.pedido_id = pedido.pk
            if asset.cliente_id is None:
                asset.cliente_id = cliente.pk
            asset.categoria_aprovada = (categoria or asset.categoria_sugerida or "")[:80]
            asset.estado_revisao = "aprovado"  # clique humano explícito na revisão
            asset.aprovado_por = perfil_nome or "nao identificado"
            asset.save(update_fields=["info_extraida", "pedido", "cliente",
                                      "categoria_aprovada", "estado_revisao", "aprovado_por"])
            vinculados.append(asset)
    return pedido, vinculados, ignorados, cliente_criado
