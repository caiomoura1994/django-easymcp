from django.conf import settings
from django.db import IntegrityError, transaction
from django.shortcuts import render
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet
from shop.mcp import mcp, private

from .models import Order, Product


def home(request):
    return render(request, "shop.html", {"resource": settings.EASYMCP["PUBLIC_URL"]})


@private.tool
@mcp.tool
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def catalog(request):
    """List product names and SKUs."""
    return Response(list(Product.objects.order_by("sku").values("sku", "name")))


class OrderSerializer(serializers.ModelSerializer):
    quantity = serializers.IntegerField(min_value=1, max_value=100)

    class Meta:
        model = Order
        fields = ("id", "reference", "product", "quantity", "shipped")
        read_only_fields = ("id", "shipped")


class OrderViewSet(ModelViewSet):
    serializer_class = OrderSerializer
    permission_classes = [IsAuthenticated]
    lookup_value_converter = "int"

    def get_queryset(self):
        return Order.objects.filter(store__owner=self.request.user)

    def perform_create(self, serializer):
        try:
            with transaction.atomic():
                serializer.save(store=self.request.user.store)
        except IntegrityError:
            raise ValidationError({"reference": "Use a unique order reference."}) from None
