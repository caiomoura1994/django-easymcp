from django.contrib.auth.views import LogoutView
from django.urls import include, path
from orders.views import OrderViewSet, catalog, home
from rest_framework.routers import SimpleRouter

from .mcp import mcp, private

router = SimpleRouter(use_regex_path=False)
router.register("orders", OrderViewSet, basename="orders")
for server in (mcp, private):
    server.register(OrderViewSet, actions=["list", "retrieve", "create"])

urlpatterns = [
    path("", home, name="home"),
    path("logout/", LogoutView.as_view(next_page="/"), name="logout"),
    path("api/catalog/", catalog, name="catalog"),
    path("api/", include(router.urls)),
    path("private/mcp", private.as_view()),
    *mcp.urlpatterns(),
]
