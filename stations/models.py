from django.db import models


class City(models.Model):
    """A US place with a centroid, used to geocode stations and "City, ST" inputs."""

    class Source(models.TextChoices):
        GAZETTEER = "gazetteer"
        NOMINATIM = "nominatim"

    name = models.CharField(max_length=128)
    # Normalised name (see stations.normalize.city_key); lookups go through this.
    key = models.CharField(max_length=128)
    state = models.CharField(max_length=2)
    lat = models.FloatField()
    lon = models.FloatField()
    source = models.CharField(max_length=16, choices=Source.choices)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["key", "state"], name="unique_city_key")]

    def __str__(self):
        return f"{self.name}, {self.state}"


class FuelStation(models.Model):
    """A US truck stop from the price CSV, placed at its city's centroid."""

    id = models.IntegerField(primary_key=True)  # OPIS Truckstop ID
    name = models.CharField(max_length=128)
    address = models.CharField(max_length=256)
    city = models.CharField(max_length=128)
    state = models.CharField(max_length=2, db_index=True)
    rack_id = models.IntegerField()
    # The CSV has up to 8 decimals; keep them so cost totals are exact.
    price = models.DecimalField(max_digits=12, decimal_places=8)
    lat = models.FloatField()
    lon = models.FloatField()

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state})"
