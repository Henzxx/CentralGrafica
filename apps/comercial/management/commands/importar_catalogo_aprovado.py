"""Importa o catálogo APROVADO (fixtures_ficticios/catalogo_aprovado.json). Idempotente.

Cria/atualiza Product + PriceRule ativa por item. O custo de referência vai para a
descrição do produto (o custo digitado no orçamento continua sendo do item); nenhum
percentual é inventado — só os aprovados na planilha. Itens pendentes ficam fora.
"""
import json
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.comercial.models import PriceRule, Product


class Command(BaseCommand):
    help = "Importa produtos e regras de preço aprovados (catalogo_aprovado.json). Idempotente."

    def add_arguments(self, parser):
        parser.add_argument("--arquivo", default=None, help="Padrao: fixtures_ficticios/catalogo_aprovado.json")

    def handle(self, *args, **options):
        caminho = Path(options["arquivo"]) if options["arquivo"] else (
            settings.BASE_DIR / "fixtures_ficticios" / "catalogo_aprovado.json")
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
        criados = regras = 0
        for item in dados["itens"]:
            descricao = (
                f"Custo de referência: R$ {Decimal(str(item['custo_referencia'])):.2f} por {item['unidade']}. "
                f"{item.get('observacoes', '')}"
            ).strip()
            produto, criado = Product.objects.get_or_create(
                nome=item["nome"],
                defaults={"categoria": item["categoria"], "descricao": descricao})
            if not criado and produto.descricao != descricao:
                produto.descricao = descricao
                produto.categoria = item["categoria"]
                produto.save(update_fields=["descricao", "categoria"])
            criados += int(criado)
            regra, regra_criada = PriceRule.objects.get_or_create(
                produto=produto, tipo=item["tipo_regra"],
                percentual=Decimal(str(item["percentual_fracao"])),
                defaults={"ativa": True, "aprovado_por": dados.get("aprovado_por", "catalogo_aprovado")})
            if not regra.ativa:
                regra.ativa = True
                regra.save(update_fields=["ativa"])
            regras += int(regra_criada)
        self.stdout.write(self.style.SUCCESS(
            f"Catálogo aprovado OK: {len(dados['itens'])} item(ns), "
            f"{criados} produto(s) criado(s), {regras} regra(s) criada(s)."))
