import csv
import hashlib
import io
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.agenda.models import Client, normalizar_telefone
from apps.core.files_security import limpar_nome_seguro
from apps.core.models import registrar_auditoria
from apps.financeiro.models import CashEntry

from .models import FileAsset, ImportBatch
from .services import arquivar_apos_aprovacao, criar_asset_de_arquivo, ingestar_downloads
from .services import escanear_pasta as escanear_pasta_service


def arquivos_lista(request):
    return render(request, "arquivos/lista.html", {
        "arquivos": FileAsset.objects.select_related("cliente", "pedido")[:100],
        "pendentes": FileAsset.objects.filter(estado_revisao__in=("recebido", "revisao_manual")),
        "clientes": Client.objects.filter(ativo=True),
    })


def _ingestar(request, caminho: Path):
    def _aud(asset):
        registrar_auditoria(request, "receber_arquivo", "FileAsset", asset.pk,
                            depois={"nome": asset.nome_original,
                                    "categoria_sugerida": asset.categoria_sugerida,
                                    "cliente_legado": asset.cliente_legado,
                                    "tema": asset.identificador_tema,
                                    "detalhes": asset.detalhes_tecnicos,
                                    "confianca": asset.confianca_classificacao})

    res = criar_asset_de_arquivo(caminho, settings.MAX_UPLOAD_MB, _aud)
    if res["status"] == "rejeitado":
        messages.error(request, f"Arquivo rejeitado: {res['motivo']}")
        return None
    if res["status"] == "duplicado":
        messages.warning(request, "Arquivo já registrado (mesmo SHA-256); duplicata ignorada.")
        return FileAsset.objects.filter(pk=res["asset_id"]).first()
    return FileAsset.objects.filter(pk=res["asset_id"]).first()


def monitor(request):
    """Substitui a GUI Tkinter do Organizador: status da entrada na web."""
    from django.db.models import Count

    triagem_counts = {}
    for row in FileAsset.objects.values("categoria_sugerida", "categoria_aprovada"):
        cat = row["categoria_aprovada"] or row["categoria_sugerida"] or "revisao_manual"
        triagem_counts[cat] = triagem_counts.get(cat, 0) + 1
    return render(request, "arquivos/monitor.html", {
        "pasta_entrada": settings.INTAKE_DIR,
        "janela_minutos": settings.INTAKE_JANELA_MINUTOS,
        "total": FileAsset.objects.count(),
        "por_estado": FileAsset.objects.values("estado_revisao").annotate(n=Count("id")),
        "por_categoria": FileAsset.objects.values("categoria_sugerida").annotate(n=Count("id")).order_by("-n")[:10],
        "triagem_counts": triagem_counts,
        "recentes": FileAsset.objects.select_related("cliente").order_by("-criado_em")[:20],
        "pendentes_print": FileAsset.objects.filter(info_extraida__is_print=True,
                                                    estado_revisao__in=("recebido", "revisao_manual")).count(),
    })


@require_POST
def arquivo_upload(request):
    upload = request.FILES.get("arquivo")
    if not upload:
        messages.error(request, "Selecione um arquivo.")
        return redirect("arquivos")
    nome_seguro = limpar_nome_seguro(upload.name)
    destino_dir = settings.INTAKE_DIR / "uploads"
    destino_dir.mkdir(parents=True, exist_ok=True)
    destino = destino_dir / nome_seguro
    # Nunca sobrescrever original: sufixa versao em caso de colisao
    contador = 1
    while destino.exists():
        contador += 1
        destino = destino_dir / f"{destino.stem}__v{contador}{destino.suffix}"
    with open(destino, "wb") as f:
        f.writelines(upload.chunks())
    asset = _ingestar(request, destino)
    if asset:
        messages.success(request, "Arquivo recebido e registrado (não executado).")
    return redirect("arquivos")


@require_POST
def escanear_pasta(request):
    pasta = settings.INTAKE_DIR
    if not pasta.exists():
        messages.warning(request, f"Pasta de entrada não encontrada: {pasta}")
        return redirect("arquivos")
    def _aud(asset):
        registrar_auditoria(request, "receber_arquivo", "FileAsset", asset.pk,
                            depois={"nome": asset.nome_original, "origem": "varredura"})

    relatorio = escanear_pasta_service(pasta, settings.MAX_UPLOAD_MB, registrar_auditoria_fn=_aud)
    novos = sum(1 for r in relatorio if r["status"] == "criado")
    ignorados = len(relatorio) - novos
    messages.success(request, f"Varredura concluída: {novos} arquivo(s) registrado(s), {ignorados} ignorado(s)/duplicado(s).")
    return redirect("arquivos")


@require_POST
def arquivo_classificar(request, pk):
    asset = get_object_or_404(FileAsset, pk=pk)
    asset.categoria_aprovada = request.POST.get("categoria", "").strip()
    asset.estado_revisao = "aprovado"
    asset.aprovado_por = getattr(request, "perfil_nome", "") or "nao identificado"
    cliente_id = request.POST.get("cliente_id")
    if cliente_id:
        asset.cliente_id = cliente_id
    pedido_id = request.POST.get("pedido_id")
    if pedido_id:
        asset.pedido_id = pedido_id
    asset.save(update_fields=["categoria_aprovada", "estado_revisao", "aprovado_por", "cliente", "pedido"])
    registrar_auditoria(request, "classificar_arquivo", "FileAsset", pk,
                        depois={"categoria": asset.categoria_aprovada})
    try:
        arch = arquivar_apos_aprovacao(asset, perfil=getattr(request, "perfil_nome", "") or "")
        registrar_auditoria(request, "arquivar_arquivo", "FileAsset", pk,
                            depois={"arquivamento": arch.get("status"), "destinos": arch.get("destinos", [])})
        messages.success(request, f"Classificação aprovada e arquivamento: {arch.get('status')}.")
    except Exception:  # noqa: BLE001 - aprovacao ja gravada; arquivamento pode ser refeito
        messages.success(request, "Classificação aprovada manualmente e registrada (arquivamento pendente).")
    return redirect("arquivos")


@require_POST
def escanear_downloads(request):
    """Ingere (copia) arquivos da pasta de downloads do WhatsApp p/ INTAKE_DIR e registra."""
    fonte = Path(getattr(settings, "DOWNLOAD_DIR", ""))
    if not fonte.exists():
        messages.warning(request, f"Pasta de downloads não encontrada: {fonte}")
        return redirect("arquivos")

    def _aud(asset):
        registrar_auditoria(request, "receber_arquivo", "FileAsset", asset.pk,
                            depois={"nome": asset.nome_original, "origem": "varredura-downloads",
                                    "categoria_sugerida": asset.categoria_sugerida,
                                    "tema": asset.identificador_tema,
                                    "detalhes": asset.detalhes_tecnicos,
                                    "confianca": asset.confianca_classificacao})

    relatorio = ingestar_downloads(fonte, settings.INTAKE_DIR, janela_minutos=0,
                                   registrar_auditoria_fn=_aud)
    novos = sum(1 for r in relatorio if r["status"] == "criado")
    messages.success(request, f"Downloads: {novos} arquivo(s) registrado(s), "
                              f"{len(relatorio) - novos} ignorado(s)/duplicado(s).")
    return redirect("arquivos")


def arquivo_baixar(request, pk):
    asset = get_object_or_404(FileAsset, pk=pk)
    caminho = Path(asset.caminho)
    if not caminho.exists():
        raise Http404("Arquivo não encontrado no servidor.")
    registrar_auditoria(request, "baixar_arquivo", "FileAsset", pk, depois={"nome": asset.nome_original})
    return FileResponse(open(caminho, "rb"), as_attachment=True, filename=asset.nome_original)


# ---------- Importacao de planilhas (CSV) com previa + dedup idempotente ----------
def _ler_csv(upload):
    texto = upload.read().decode("utf-8-sig")
    leitor = csv.DictReader(io.StringIO(texto))
    linhas = [
        {(k or "").strip().lower(): (v or "").strip() for k, v in linha.items()} for linha in leitor]
    return leitor.fieldnames or [], linhas


def _chave_dedup_caixa(linha):
    base = "|".join([linha.get("data", ""), normalizar_telefone(linha.get("telefone", "")),
                     linha.get("cliente", "").lower(), linha.get("servico", linha.get("produto", "")).lower(),
                     linha.get("valor", "")])
    return hashlib.sha256(base.encode()).hexdigest()[:40]


def importar(request):
    preview = None
    if request.method == "POST":
        upload = request.FILES.get("planilha")
        tipo = request.POST.get("tipo", "caixa")
        if not upload:
            messages.error(request, "Selecione a planilha CSV.")
            return redirect("importar")
        bruto = upload.read()
        sha = hashlib.sha256(bruto).hexdigest()
        upload.seek(0)
        campos, linhas = _ler_csv(upload)
        if ImportBatch.objects.filter(sha256=sha, origem=tipo).exists():
            messages.warning(request, "Este arquivo já foi importado (lote duplicado ignorado).")
            return redirect("importar")
        lote = ImportBatch.objects.create(
            arquivo_nome=upload.name, sha256=sha, origem=tipo,
            usuario=getattr(request, "perfil_nome", "") or "nao identificado",
            linhas_lidas=len(linhas))
        importados = ignorados = 0
        erros = []
        for i, linha in enumerate(linhas, start=2):
            try:
                if tipo == "caixa":
                    chave = _chave_dedup_caixa(linha)
                    if CashEntry.objects.filter(chave_dedup=chave).exists():
                        ignorados += 1
                        continue
                    nome_cliente = linha.get("cliente", "")
                    tel = normalizar_telefone(linha.get("telefone", ""))
                    cliente = None
                    if nome_cliente:
                        cliente = Client.objects.filter(nome__iexact=nome_cliente).first() or \
                            Client.objects.filter(telefone_normalizado=tel).first() if tel else \
                            Client.objects.filter(nome__iexact=nome_cliente).first()
                        if cliente is None:
                            cliente = Client.objects.create(nome=nome_cliente, telefone=linha.get("telefone", ""))
                    CashEntry.objects.create(
                        cliente=cliente, tipo="entrada", categoria="importado",
                        descricao=linha.get("servico", linha.get("produto", "")),
                        valor=Decimal(linha.get("valor", "0").replace(".", "").replace(",", ".")
                                      if "," in linha.get("valor", "") else linha.get("valor", "0") or "0"),
                        data=linha.get("data") or None, origem="importado", chave_dedup=chave)
                else:  # estamparia: cria itens de agenda/pedido leve via WorkItem
                    from apps.agenda.models import WorkItem

                    chave = hashlib.sha256(upload.name.encode() + repr(sorted(linha.items())).encode()).hexdigest()[:40]
                    if WorkItem.objects.filter(legacy_id=f"import:{chave}").exists():
                        ignorados += 1
                        continue
                    WorkItem.objects.create(
                        titulo=f"{linha.get('produto','Produto')} — {linha.get('cliente','')}",
                        tipo="tarefa", area="estamparia", cliente_legado=linha.get("cliente", ""),
                        notas=f"status_envio: {linha.get('status_envio','')} | quantidade: {linha.get('quantidade','')}",
                        legacy_id=f"import:{chave}", origem="planilha_estamparia")
                importados += 1
            except (InvalidOperation, ValueError, TypeError) as exc:
                erros.append({"linha": i, "erro": str(exc)})
                ignorados += 1
        lote.linhas_importadas, lote.linhas_ignoradas, lote.erros = importados, ignorados, erros
        lote.save(update_fields=["linhas_importadas", "linhas_ignoradas", "erros"])
        registrar_auditoria(request, "importar_planilha", "ImportBatch", lote.pk,
                            depois={"arquivo": lote.arquivo_nome, "importadas": importados, "ignoradas": ignorados})
        preview = {"lote": lote, "campos": campos, "total": len(linhas)}
        messages.success(request, f"Importação concluída: {importados} importadas, {ignorados} ignoradas/duplicadas.")
    return render(request, "arquivos/importar.html", {
        "preview": preview, "lotes": ImportBatch.objects.order_by("-criado_em")[:10]})
