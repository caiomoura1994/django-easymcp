from django.conf import settings
from django.db import models


class Store(models.Model):
    name = models.CharField(max_length=80)
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)


class Product(models.Model):
    sku = models.SlugField(primary_key=True)
    name = models.CharField(max_length=80)
    stock = models.PositiveIntegerField()


class Order(models.Model):
    store = models.ForeignKey(Store, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    reference = models.SlugField(max_length=48)
    shipped = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("store", "reference"), name="unique_store_reference")
        ]
        ordering = ["id"]
