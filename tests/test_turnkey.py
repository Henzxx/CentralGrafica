"""Pacote turnkey: clone limpo sobe sem dados fictícios (perfis + catálogo aprovado)."""
import pytest
from django.core.management import call_command

from apps.comercial.models import PriceRule, Product
from apps.core.models import Profile


@pytest.mark.django_db
def test_criar_perfis_sem_dados_ficticios():
    call_command("criar_perfis")
    call_command("criar_perfis")  # idempotente
    assert Profile.objects.count() == 4
    assert set(Profile.objects.values_list("papel", flat=True)) == {
        "administrador", "atendimento", "producao", "consulta"}
    assert Product.objects.count() == 0  # nenhum cliente/produto fictício junto


@pytest.mark.django_db
def test_importar_catalogo_aprovado_idempotente_e_sem_pendente():
    call_command("importar_catalogo_aprovado")
    call_command("importar_catalogo_aprovado")  # idempotente
    assert Product.objects.count() == 5
    assert PriceRule.objects.filter(ativa=True).count() == 5
    assert not Product.objects.filter(nome__icontains="Panfleto").exists()  # pendente ficou fora
    banner = Product.objects.get(nome__startswith="Banner Lona")
    regra = banner.regras_preco.get()
    assert regra.tipo == "acrescimo" and str(regra.percentual) == "1.2000"
    cartao = Product.objects.get(nome__startswith="Cartão de Visita")
    regra_c = cartao.regras_preco.get()
    assert regra_c.tipo == "margem" and str(regra_c.percentual) == "0.5500"
