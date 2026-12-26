from django import forms

from apps.agenda.models import Client

from .models import Campaign, Material, Order, PriceRule, Product, Quote, QuoteItem, Supplier


class ClientForm(forms.ModelForm):
    class Meta:
        model = Client
        fields = ["nome", "telefone", "email", "observacoes"]


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ["nome", "categoria", "descricao", "etapas"]


class SupplierForm(forms.ModelForm):
    class Meta:
        model = Supplier
        fields = ["nome", "contato", "observacoes"]


class MaterialForm(forms.ModelForm):
    class Meta:
        model = Material
        fields = ["nome", "fornecedor", "unidade_compra", "unidade_consumo", "custo", "data_referencia", "fonte"]
        widgets = {"data_referencia": forms.DateInput(attrs={"type": "date"})}


class PriceRuleForm(forms.ModelForm):
    class Meta:
        model = PriceRule
        fields = ["produto", "categoria", "tipo", "percentual", "refugo_pct", "taxas_pct", "aprovado_por"]
        help_texts = {"percentual": "Fração: 1.00 = 100%. Acréscimo de 100% dobra o custo; não é margem de 100%."}


class QuoteForm(forms.ModelForm):
    class Meta:
        model = Quote
        fields = ["cliente", "versao", "validade", "prazo_estimado", "observacoes"]
        widgets = {"validade": forms.DateInput(attrs={"type": "date"})}


class QuoteItemForm(forms.ModelForm):
    class Meta:
        model = QuoteItem
        fields = ["produto", "descricao", "categoria", "quantidade", "especificacoes",
                  "custo_unitario", "custo_acabamento", "custo_mao_de_obra", "custo_embalagem"]


class OrderForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ["quote", "cliente", "prazo_prometido", "responsavel"]
        widgets = {"prazo_prometido": forms.DateTimeInput(attrs={"type": "datetime-local"})}


class CampaignForm(forms.ModelForm):
    class Meta:
        model = Campaign
        fields = ["nome", "data_referencia", "periodo_sugerido", "publico", "produtos", "materiais", "status", "notas"]
        widgets = {"data_referencia": forms.DateInput(attrs={"type": "date"})}
