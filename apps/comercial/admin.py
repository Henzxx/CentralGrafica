from django.contrib import admin

from .models import (
    Campaign,
    Material,
    Order,
    OrderItem,
    PriceRule,
    Product,
    Quote,
    QuoteItem,
    Supplier,
)


class QuoteItemInline(admin.TabularInline):
    model = QuoteItem
    extra = 0


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0


@admin.register(Quote)
class QuoteAdmin(admin.ModelAdmin):
    inlines = [QuoteItemInline]
    list_display = ("id", "cliente", "versao", "status")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    inlines = [OrderItemInline]
    list_display = ("numero", "cliente", "status", "prazo_prometido")


for _m in (Supplier, Material, Product, PriceRule, Campaign):
    admin.site.register(_m)
