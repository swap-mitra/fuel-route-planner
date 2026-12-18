from urllib.parse import urlencode

from django.shortcuts import render
from django.urls import reverse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import RoutePlanRequest, location_param
from api.services import plan_route
from planner.optimizer import InfeasibleRoute
from routing.geocode import GeocodingUnavailable, LocationError
from routing.osrm import RouteNotFound, RoutingError
from stations.index import station_index


def _plan(data: dict) -> tuple[int, dict]:
    """Run the planner on validated input; map domain errors to a status and body."""
    try:
        return status.HTTP_200_OK, plan_route(**data)
    except LocationError as exc:
        return status.HTTP_400_BAD_REQUEST, {"detail": str(exc)}
    except InfeasibleRoute as exc:
        return status.HTTP_422_UNPROCESSABLE_ENTITY, {
            "detail": str(exc),
            "gap_from_mile": round(exc.from_mile, 1),
            "gap_to_mile": round(exc.to_mile, 1),
        }
    except RouteNotFound as exc:
        return status.HTTP_422_UNPROCESSABLE_ENTITY, {"detail": str(exc)}
    except (RoutingError, GeocodingUnavailable) as exc:
        return status.HTTP_502_BAD_GATEWAY, {"detail": str(exc)}


class RoutePlanView(APIView):
    """POST a start and finish; get the route, cheapest fuel stops and total cost."""

    def post(self, request):
        body = RoutePlanRequest(data=request.data)
        body.is_valid(raise_exception=True)
        code, result = _plan(body.validated_data)
        if code == status.HTTP_200_OK:
            query = {
                "start": location_param(body.validated_data["start"]),
                "finish": location_param(body.validated_data["finish"]),
                "start_fuel_level": body.validated_data["start_fuel_level"],
            }
            result["map_url"] = f"{reverse('route-map')}?{urlencode(query)}"
        return Response(result, status=code)


def route_map(request):
    """HTML map of the same plan. Shares the route cache, so opening it after the JSON
    call costs no routing call."""
    body = RoutePlanRequest(data=request.GET.dict())
    if not body.is_valid():
        errors = "; ".join(f"{field}: {' '.join(msgs)}" for field, msgs in body.errors.items())
        return render(request, "api/map.html", {"error": errors}, status=400)
    code, result = _plan(body.validated_data)
    if code != status.HTTP_200_OK:
        return render(request, "api/map.html", {"error": result["detail"]}, status=code)
    return render(
        request,
        "api/map.html",
        {
            "plan": result,
            "start_label": location_param(body.validated_data["start"]),
            "finish_label": location_param(body.validated_data["finish"]),
        },
    )


class HealthView(APIView):
    """Ready once stations are loaded; 503 means the import has not been run."""

    def get(self, request):
        loaded = len(station_index())
        if not loaded:
            return Response(
                {"status": "no stations loaded", "stations_loaded": 0},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"status": "ok", "stations_loaded": loaded})
