from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from api.serializers import RoutePlanRequest
from api.services import plan_route
from planner.optimizer import InfeasibleRoute
from routing.geocode import GeocodingUnavailable, LocationError
from routing.osrm import RouteNotFound, RoutingError


class RoutePlanView(APIView):
    """POST a start and finish; get the route, cheapest fuel stops and total cost."""

    def post(self, request):
        body = RoutePlanRequest(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            return Response(plan_route(**body.validated_data))
        except LocationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except InfeasibleRoute as exc:
            return Response(
                {
                    "detail": str(exc),
                    "gap_from_mile": round(exc.from_mile, 1),
                    "gap_to_mile": round(exc.to_mile, 1),
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except RouteNotFound as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        except (RoutingError, GeocodingUnavailable) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
