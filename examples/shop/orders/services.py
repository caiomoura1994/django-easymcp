from django.shortcuts import get_object_or_404

from .models import Product


def stock(sku: str) -> int:
    """Return units in stock for a product SKU (for example, mug)."""
    return get_object_or_404(Product, pk=sku).stock
