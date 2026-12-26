from django import forms

from .models import CashEntry


class CashEntryForm(forms.ModelForm):
    class Meta:
        model = CashEntry
        fields = ["cliente", "pedido", "tipo", "categoria", "descricao", "valor", "data", "forma_pagamento"]
        widgets = {"data": forms.DateInput(attrs={"type": "date"})}
