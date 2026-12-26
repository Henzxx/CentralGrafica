"""Carga de dados 100% ficticios (fixtures_ficticios) para desenvolvimento/teste. Idempotente."""
from decimal import Decimal

from django.core.management.base import BaseCommand

from apps.agenda.models import Client, RecurringReceivable, WorkItem
from apps.arquivos.services import escanear_pasta
from apps.comercial.models import Order, PriceRule, Product
from apps.core.models import Profile
from apps.financeiro.models import CashEntry


class Command(BaseCommand):
    help = "Cria perfis, clientes, produtos ficticios (sem regra de preco inventada) e varre fixtures."

    def handle(self, *args, **options):
        for nome, papel in [("Administrador", "administrador"), ("Atendimento", "atendimento"),
                            ("Producao", "producao"), ("Consulta", "consulta")]:
            Profile.objects.get_or_create(nome=nome, defaults={"papel": papel})
        alfa, _ = Client.objects.get_or_create(nome="Studio Alfa Teste",
                                               defaults={"telefone": "73999990001"})
        padaria, _ = Client.objects.get_or_create(nome="Padaria Modelo",
                                                  defaults={"telefone": "73999990002"})
        Product.objects.get_or_create(nome="Cartao de Visita 1000un frente e verso",
                                      defaults={"categoria": "cartoes_visita",
                                                "etapas": "conferencia, producao, acabamento, revisao"})
        Product.objects.get_or_create(nome="Banner 90x120", defaults={"categoria": "banners"})
        Product.objects.get_or_create(nome="Caneca Ceramica", defaults={"categoria": "canecas"})
        # NOTA: nenhuma PriceRule e criada aqui — percentuais devem ser aprovados pela empresa.
        WorkItem.objects.get_or_create(titulo="Reuniao ficticia com Studio Alfa", legacy_id="seed-ficticio-1",
                                       defaults={"tipo": "reuniao", "cliente": alfa, "origem": "seed_ficticio"})
        RecurringReceivable.objects.get_or_create(legacy_id="seed-ficticio-rec-1",
                                                  defaults={"cliente": alfa, "dia": 10,
                                                            "valor": Decimal("500.00")})
        CashEntry.objects.get_or_create(chave_dedup="seed-ficticio-caixa-1",
                                        defaults={"cliente": alfa, "tipo": "entrada",
                                                  "descricao": "Cartao de Visita 1000un (ficticio)",
                                                  "valor": Decimal("180.00"), "origem": "importado"})
        from django.conf import settings

        rel = escanear_pasta(settings.INTAKE_DIR)
        self.stdout.write(self.style.SUCCESS(
            f"Seed ficticio aplicado. Arquivos nas fixtures: {len(rel)} (use 'Escanear pasta' na tela de Arquivos)."))
        _ = (padaria, Order, PriceRule)
