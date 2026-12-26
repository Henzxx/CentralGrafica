from django import forms

from .models import RecurringReceivable, WorkItem


class WorkItemForm(forms.ModelForm):
    class Meta:
        model = WorkItem
        fields = ["titulo", "tipo", "area", "quem", "responsavel", "cliente", "cliente_legado",
                  "pedido", "data", "hora", "prioridade", "status", "notas"]
        widgets = {
            "data": forms.DateInput(attrs={"type": "date"}),
            "hora": forms.TimeInput(attrs={"type": "time"}),
            "notas": forms.Textarea(attrs={"rows": 3}),
        }


class RecurringForm(forms.ModelForm):
    class Meta:
        model = RecurringReceivable
        fields = ["cliente", "cliente_legado", "dia", "valor", "notas"]
