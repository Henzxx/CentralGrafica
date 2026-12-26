from decimal import Decimal

from django.contrib import messages
from django.db.models import Sum
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.core.models import registrar_auditoria

from .forms import CashEntryForm
from .models import CashEntry


def caixa(request):
    total_entradas = CashEntry.objects.filter(tipo="entrada").aggregate(t=Sum("valor"))["t"] or Decimal(0)
    total_saidas = CashEntry.objects.filter(tipo="saida").aggregate(t=Sum("valor"))["t"] or Decimal(0)
    return render(request, "financeiro/caixa.html", {
        "lancamentos": CashEntry.objects.select_related("cliente", "pedido")[:100],
        "total_entradas": total_entradas, "total_saidas": total_saidas,
        "saldo": total_entradas - total_saidas, "form": CashEntryForm(),
    })


@require_POST
def lancar(request):
    form = CashEntryForm(request.POST)
    if form.is_valid():
        entry = form.save()
        registrar_auditoria(request, "lancar_caixa", "CashEntry", entry.pk,
                            depois={"tipo": entry.tipo, "valor": str(entry.valor)})
        messages.success(request, "Lançamento registrado no caixa.")
    else:
        messages.error(request, "Verifique tipo/valor do lançamento.")
    return redirect("caixa")
