from datetime import timedelta

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.models import registrar_auditoria

from .forms import RecurringForm, WorkItemForm
from .models import Client, RecurringReceivable, WorkItem


def agenda(request):
    hoje = timezone.localdate()
    q = (request.GET.get("q") or "").strip()
    cliente_f = (request.GET.get("cliente") or "").strip()
    semana_ini = hoje - timedelta(days=hoje.weekday())  # segunda-feira
    if request.GET.get("semana"):
        try:
            from datetime import datetime

            semana_ini = datetime.strptime(request.GET["semana"], "%Y-%m-%d").date()
        except ValueError:
            pass
    itens = WorkItem.objects.select_related("cliente").filter(
        data__gte=semana_ini, data__lte=semana_ini + timedelta(days=6))
    if cliente_f:
        itens = itens.filter(Q(cliente__nome__icontains=cliente_f) | Q(cliente_legado__icontains=cliente_f))
    atrasados = WorkItem.objects.filter(feito=False, data__lt=hoje).exclude(data=None)
    if cliente_f:
        atrasados = atrasados.filter(Q(cliente__nome__icontains=cliente_f) | Q(cliente_legado__icontains=cliente_f))
    return render(request, "agenda/agenda.html", {
        "itens": itens.order_by("data", "hora", "titulo"),
        "atrasados": atrasados.order_by("data", "hora")[:20],
        "semana_ini": semana_ini,
        "semana_ant": semana_ini - timedelta(days=7),
        "semana_prox": semana_ini + timedelta(days=7),
        "hoje": hoje, "q": q, "cliente_f": cliente_f,
        "clientes": Client.objects.filter(ativo=True),
        "form": WorkItemForm(),
    })


@require_POST
def item_criar(request):
    form = WorkItemForm(request.POST)
    if form.is_valid():
        item = form.save()
        registrar_auditoria(request, "criar", "WorkItem", item.pk, depois={"titulo": item.titulo})
        messages.success(request, "Item salvo na agenda.")
    else:
        messages.error(request, "Verifique o formulário da agenda.")
    return redirect("agenda")


@require_POST
def item_toggle(request, pk):
    item = get_object_or_404(WorkItem, pk=pk)
    antes = {"feito": item.feito}
    item.status = "pendente" if item.feito else "concluido"
    item.save(update_fields=["status", "feito"])
    registrar_auditoria(request, "alternar_feito", "WorkItem", pk, antes=antes, depois={"feito": item.feito})
    return redirect(request.META.get("HTTP_REFERER") or "agenda")


def recebimentos(request):
    ym = request.GET.get("ym") or timezone.localdate().strftime("%Y-%m")
    recs = RecurringReceivable.objects.filter(ativo=True).select_related("cliente").order_by("dia")
    return render(request, "agenda/recebimentos.html", {
        "recs": recs, "ym": ym, "form": RecurringForm(),
    })


@require_POST
def recebimento_criar(request):
    form = RecurringForm(request.POST)
    if form.is_valid():
        rec = form.save()
        registrar_auditoria(request, "criar", "RecurringReceivable", rec.pk,
                            depois={"cliente": rec.nome_cliente, "dia": rec.dia, "valor": str(rec.valor)})
        messages.success(request, "Recebimento recorrente salvo.")
    else:
        messages.error(request, "Verifique dia/valor do recebimento.")
    return redirect("recebimentos")


@require_POST
def recebimento_marcar(request, pk):
    rec = get_object_or_404(RecurringReceivable, pk=pk)
    ym = request.POST.get("ym") or timezone.localdate().strftime("%Y-%m")
    novo = not rec.recebido_em(ym)
    rec.marcar(ym, novo)
    registrar_auditoria(request, "marcar_recebido", "RecurringReceivable", pk,
                        depois={"ym": ym, "recebido": novo})
    return redirect(f"{request.path.rsplit('/', 2)[0].rsplit('/', 1)[0]}/?ym={ym}" if False else "recebimentos")
