from django.urls import path

from api.views import RoutePlanView, route_map

urlpatterns = [
    path("route-plan/", RoutePlanView.as_view(), name="route-plan"),
    path("route-plan/map/", route_map, name="route-map"),
]
