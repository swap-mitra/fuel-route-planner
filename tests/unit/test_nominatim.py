import responses

from routing.geocode import NOMINATIM_URL, nominatim_lookup


def place(state, category="place", lat="33.6"):
    return {
        "lat": lat,
        "lon": "-86.0",
        "category": category,
        "address": {"ISO3166-2-lvl4": f"US-{state}"},
    }


@responses.activate
def test_returns_point_in_requested_state_and_sends_user_agent():
    responses.get(NOMINATIM_URL, json=[place("AL")])
    assert nominatim_lookup("Eastaboga", "AL", "test-agent/1") == (33.6, -86.0)
    assert responses.calls[0].request.headers["User-Agent"] == "test-agent/1"


@responses.activate
def test_rejects_match_in_another_state():
    responses.get(NOMINATIM_URL, json=[place("GA")])
    assert nominatim_lookup("Eastaboga", "AL", "test-agent/1") is None


@responses.activate
def test_no_results_is_none():
    responses.get(NOMINATIM_URL, json=[])
    assert nominatim_lookup("Nowhere", "AL", "test-agent/1") is None


@responses.activate
def test_skips_other_states_and_businesses_to_find_the_town():
    responses.get(
        NOMINATIM_URL,
        json=[
            place("MS", lat="1"),
            place("MI", category="shop", lat="2"),
            place("MI", "boundary", "3"),
        ],
    )
    assert nominatim_lookup("Canton", "MI", "test-agent/1") == (3.0, -86.0)
