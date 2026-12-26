"""Precificacao deterministica em Decimal. Acréscimo != margem (nunca confundir)."""
from decimal import ROUND_HALF_UP, Decimal

QUANT = Decimal("0.01")


def q2(value) -> Decimal:
    return Decimal(value).quantize(QUANT, rounding=ROUND_HALF_UP)


def calcular_preco(
    custo_insumo: Decimal,
    acabamento: Decimal = Decimal(0),
    mao_de_obra: Decimal = Decimal(0),
    embalagem: Decimal = Decimal(0),
    refugo_pct: Decimal = Decimal(0),
    taxas_pct: Decimal = Decimal(0),
    acrescimo_pct: Decimal | None = None,
    margem_alvo_pct: Decimal | None = None,
) -> dict:
    base_direta = sum(
        (Decimal(x) for x in [custo_insumo, acabamento, mao_de_obra, embalagem]),
        Decimal(0),
    )
    if base_direta <= 0:
        return {"status": "pendente_revisao", "motivo": "custo_ausente"}

    custo_total = q2(base_direta * (Decimal(1) + Decimal(refugo_pct)))

    if acrescimo_pct is not None:
        preco_sugerido = q2(custo_total * (Decimal(1) + Decimal(acrescimo_pct)))
        regra_usada = f"acrescimo_{acrescimo_pct}"
    elif margem_alvo_pct is not None:
        denom = Decimal(1) - Decimal(margem_alvo_pct)
        if denom <= 0:
            return {"status": "pendente_revisao", "motivo": "margem_invalida"}
        preco_sugerido = q2(custo_total / denom)
        regra_usada = f"margem_{margem_alvo_pct}"
    else:
        return {"status": "pendente_revisao", "motivo": "regra_ausente"}

    taxa_valor = q2(preco_sugerido * Decimal(taxas_pct))
    lucro_estimado = q2(preco_sugerido - custo_total - taxa_valor)
    margem_real_pct = (
        q2((lucro_estimado / preco_sugerido) * Decimal(100)) if preco_sugerido > 0 else Decimal(0)
    )
    acrescimo_real_pct = q2(((preco_sugerido - custo_total) / custo_total) * Decimal(100))

    return {
        "status": "calculado",
        "regra_usada": regra_usada,
        "custo_total": custo_total,
        "taxa_estimada": taxa_valor,
        "preco_sugerido": preco_sugerido,
        "lucro_estimado": lucro_estimado,
        "margem_real_pct": margem_real_pct,
        "acrescimo_real_pct": acrescimo_real_pct,
    }
