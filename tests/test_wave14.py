"""Masterlog 2.0 (Wave 14): price alerts, reading recaps, launchers, versioning."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import alerts  # noqa: E402


def test_alert_hits_at_or_under_target_in_any_currency():
    games = {"A": {"steam": {"final": 30.0, "currency": "EUR"}, "stores": {"deals": [{"store": "GOG", "price": 19.99}]}},
             "B": {"steam": {"final": 50.0, "currency": "USD"}}}
    rates = {"USD": 2.7, "EUR": 3.0}
    hits, out = alerts.check({"A": {"price": 20, "cur": "USD"}, "B": {"price": 40, "cur": "USD"}}, games, rates, now=1000)
    assert [h["name"] for h in hits] == ["A"]
    assert hits[0]["store"] == "GOG" and hits[0]["new"]
    assert out["A"]["said"]["t"] == 1000
    # told once: the same price doesn't speak again the next hour, a lower one does
    again, _ = alerts.check(out, games, rates, now=4600)
    assert not again[0]["new"]
    games["A"]["stores"]["deals"][0]["price"] = 15.0
    lower, _ = alerts.check(out, games, rates, now=4700)
    assert lower[0]["new"]


def test_alert_in_gel_and_playstation_price_text():
    games = {"C": {"ps": {"final": "€24,99"}}}
    hits, _ = alerts.check({"C": {"price": 80, "cur": "GEL"}}, games, {"EUR": 3.0}, ps_cur="EUR")
    assert hits and hits[0]["price"] == 24.99 and hits[0]["store"] == "PlayStation Store"
