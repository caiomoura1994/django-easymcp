"""Exercise real URL resolution, action-specific policy and identity in DRF."""

import json

import pytest
from conftest import actor, rpc
from django.core.exceptions import ImproperlyConfigured
from django.middleware.csrf import get_token
from django.test import Client, RequestFactory
from django.urls import include, path
from django_filters.rest_framework import DjangoFilterBackend
from orders.models import Order
from orders.views import OrderSerializer
from rest_framework import serializers, viewsets
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.decorators import action, api_view
from rest_framework.filters import SearchFilter
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission, IsAdminUser
from rest_framework.response import Response
from rest_framework.routers import DefaultRouter
from rest_framework.throttling import BaseThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.tokens import AccessToken

from django_easymcp import MCP

pytestmark = pytest.mark.urls(__name__)
server = MCP(
    "API",
    auth="drf",
    authentication_classes=[JWTAuthentication, TokenAuthentication, SessionAuthentication],
    forward_headers=["X-Branch"],
)


class Owner(BasePermission):
    def has_object_permission(self, request, view, obj):
        return request.user == obj.store.owner


class Blocked(BaseThrottle):
    def allow_request(self, request, view):
        return False


class Page(PageNumberPagination):
    page_size = 1


class ReportViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Order.objects.all()
    serializer_class = OrderSerializer
    permission_classes = [Owner]
    authentication_classes = [JWTAuthentication, TokenAuthentication, SessionAuthentication]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["shipped"]
    search_fields = ["reference"]
    pagination_class = Page

    def get_queryset(self):
        result = super().get_queryset()
        return result.filter(store__owner=self.request.user) if self.action == "list" else result

    @server.tool
    @action(detail=False, permission_classes=[IsAdminUser])
    def report(self, request):
        return Response(
            {
                "action": self.action,
                "method": request.method,
                "branch": request.headers.get("X-Branch"),
                "auth": type(request.auth).__name__,
            }
        )

    @server.tool
    @action(detail=False, authentication_classes=[SessionAuthentication])
    def session(self, request):
        return Response({"name": request.user.username})

    @server.tool
    @action(detail=False, throttle_classes=[Blocked])
    def costly(self, request):
        return Response({"should_never_run": True})


class Search(serializers.Serializer):
    text = serializers.CharField(max_length=10)


class Echo(APIView):
    @server.tool(query_serializer=Search)
    def get(self, request, order):
        return Response({"order": order, "text": request.query_params["text"]})

    def post(self, request, order):
        return Response({"unregistered": True})


@server.tool(method="get", route="stats:summary")
@api_view(["GET", "POST"])
def summary(request):
    return Response({"method": request.method, "name": request.resolver_match.view_name})


@server.tool(permission_classes=[IsAdminUser])
def staff():
    return True


router = DefaultRouter()
router.register("reports", ReportViewSet, basename="reports")
server.register(ReportViewSet, actions=["list", "retrieve"])
urlpatterns = [
    path("api/", include(router.urls)),
    path("echo/<int:order>/", Echo.as_view(), name="echo"),
    path("stats/", include(([path("summary/", summary, name="summary")], "stats"))),
    path("summary/", summary, name="other"),
    path("private/mcp", server.as_view()),
]


def value(c, name, **kwargs):
    result = rpc(c, name, **kwargs)["result"]
    assert not result["isError"], result
    return json.loads(result["content"][0]["text"])


def denied(c, name, status, **kwargs):
    result = rpc(c, name, **kwargs)["result"]
    assert result["isError"] and str(status) in result["content"][0]["text"]


def test_api_view_and_namespaced_route(stores):
    c = actor(stores[0])
    assert value(c, "echo", order=1, text="hello") == {"order": 1, "text": "hello"}
    for kw in [{"text": "too long a string"}, {"text": "ok", "extra": False}, {}]:
        assert rpc(c, "echo", order=1, **kw)["result"]["isError"]
    assert value(c, "summary") == {"method": "GET", "name": "stats:summary"}
    assert "error" in rpc(c, "echo_post", order=1)


def test_list_filters_pagination_and_object_permissions(stores):
    first, second = stores
    c = actor(first)
    result = value(c, "reports_list", search="alice", page=1, shipped="false")
    assert result == c.get("/api/reports/?search=alice&page=1&shipped=false").json()
    assert result["count"] == 1
    assert value(c, "reports_list", search="bob")["count"] == 0
    assert value(c, "reports_retrieve", pk=str(first.pk))["id"] == first.pk
    denied(c, "reports_retrieve", 403, pk=str(second.pk))


def test_action_policies_are_rechecked(stores):
    user = stores[0].store.owner
    c = actor(stores[0])
    c.defaults["HTTP_X_BRANCH"] = "west"
    listed = {t["name"] for t in rpc(c)["result"]["tools"]}
    assert "staff" in listed
    assert value(c, "reports_report") == {
        "action": "report",
        "method": "GET",
        "branch": "west",
        "auth": "Token",
    }
    denied(c, "reports_session", 403)
    denied(c, "reports_costly", 429)
    user.is_staff = False
    user.save()
    denied(c, "reports_report", 403)
    assert "staff" not in {t["name"] for t in rpc(c)["result"]["tools"]}
    assert "error" in rpc(c, "staff")


def test_jwt_authenticator(stores):
    user = stores[0].store.owner
    token = AccessToken.for_user(user)
    c = Client(HTTP_AUTHORIZATION="Bearer " + str(token))
    assert value(c, "reports_report")["auth"] == "AccessToken"
    assert value(c, "reports_list")["results"][0]["id"] == stores[0].pk
    user.is_active = False
    user.save()
    assert c.post("/private/mcp", {}, content_type="application/json").status_code == 401


def test_session_requires_csrf_even_for_get_tools(stores):
    c = Client(enforce_csrf_checks=True)
    c.force_login(stores[0].store.owner)
    assert c.post("/private/mcp", {}, content_type="application/json").status_code == 403
    request = RequestFactory().get("/")
    c.defaults["HTTP_X_CSRFTOKEN"] = get_token(request)
    c.cookies["csrftoken"] = request.META["CSRF_COOKIE"]
    assert value(c, "reports_session") == {"name": "alice"}


def test_ambiguous_invalid_or_duplicated_registrations():
    for options in [
        {},
        {"route": "stats:summary"},
        {"method": "GET"},
        {"method": "PUT", "route": "other"},
        {"method": "POST", "route": "other", "read_only": True},
    ]:
        bad = MCP("Bad", auth="drf")
        bad.tool(summary, **options)
        with pytest.raises(ImproperlyConfigured):
            bad.validate()
    for actions in [[], "list", ["list", "list"], ["destroy"], ["list", "unknown"]]:
        bad = MCP("Bad", auth="drf")
        with pytest.raises(ImproperlyConfigured):
            bad.register(ReportViewSet, actions=actions)
            bad.validate()
    with pytest.raises(ImproperlyConfigured):
        MCP("Bad", auth="drf", forward_headers=["X-Forwarded-Host"]).as_view()


def test_simplejwt_warning_preserves_project_settings(settings):
    from django_easymcp.apps import check_tools

    settings.SIMPLE_JWT = {"ISSUER": "trusted"}
    assert [item.id for item in check_tools(None)] == ["django_easymcp.W001"]
    assert settings.SIMPLE_JWT == {"ISSUER": "trusted"}
    settings.SIMPLE_JWT = {"ISSUER": "trusted", "AUDIENCE": "private"}
    assert not check_tools(None)


def test_session_authentication_is_explicit(settings):
    settings.REST_FRAMEWORK = {
        "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"]
    }
    with pytest.raises(ImproperlyConfigured, match="SessionAuthentication"):
        MCP("Private", auth="drf").as_view()
    MCP("Session", auth="drf", authentication_classes=[SessionAuthentication]).as_view()
