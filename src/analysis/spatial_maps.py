"""Figures for NYC taxi pickups and destinations."""

from pathlib import Path

import shapefile
from matplotlib.collections import PatchCollection
from matplotlib.colors import SymLogNorm
from matplotlib.figure import Figure
from matplotlib.patches import PathPatch
from matplotlib.path import Path as PolygonPath
from matplotlib.ticker import MaxNLocator, StrMethodFormatter


BOUNDARIES = (
    Path(__file__).resolve().parents[2] / "data/reference/taxi_zones/taxi_zones.shp"
)


def pickup_map(pickups, *, title, boundary_path=BOUNDARIES):
    """Map IDs 2–263, filling unlisted zones with zero pickups.

    Colors use a symmetric logarithmic scale with a linear interval from
    zero to one. The legend gives the original pickup counts.
    """
    pickups_by_zone = pickups.set_index("PULocationID")["pickup_count"]
    patches = []
    counts = []
    with shapefile.Reader(str(boundary_path)) as boundaries:
        for feature in boundaries.iterShapeRecords():
            zone_id = feature.record["LocationID"]
            if 2 <= zone_id <= 263:
                shape = feature.shape
                endpoints = [*shape.parts, len(shape.points)]
                rings = [
                    PolygonPath(shape.points[start:end], closed=True)
                    for start, end in zip(endpoints, endpoints[1:])
                ]
                patches.append(PathPatch(PolygonPath.make_compound_path(*rings)))
                counts.append(pickups_by_zone.get(zone_id, 0))

    figure = Figure(figsize=(8, 7), layout="constrained")
    axes = figure.subplots()
    colors = PatchCollection(
        patches,
        cmap="YlGnBu",
        norm=SymLogNorm(linthresh=1, vmin=0, vmax=max(1, max(counts))),
        edgecolors="#526470",
        linewidths=0.25,
    )
    colors.set_array(counts)
    axes.add_collection(colors)
    axes.autoscale_view()
    axes.set_aspect("equal")
    axes.set_axis_off()
    axes.set_title(title)
    figure.colorbar(
        colors,
        ax=axes,
        shrink=0.72,
        label="Pickups (log color scale)",
        format=StrMethodFormatter("{x:,.0f}"),
    )
    return figure


def destination_chart(destinations, *, title):
    """Show the supplied destination ranking and its original trip counts."""
    positions = range(len(destinations))
    counts = destinations["trip_count"]
    figure = Figure(figsize=(9, max(3.2, 1.8 + 0.38 * len(destinations))), layout="constrained")
    axes = figure.subplots()
    bars = axes.barh(positions, counts, color="#227785")
    axes.bar_label(bars, labels=[f"{count:,}" for count in counts], padding=4)
    axes.set_yticks(positions, labels=destinations["do_zone"])
    axes.invert_yaxis()
    axes.margins(x=0.15)
    axes.xaxis.set_major_locator(MaxNLocator(integer=True))
    axes.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    axes.set_xlabel("Trips")
    axes.set_title(title, loc="left")
    axes.set_axisbelow(True)
    axes.grid(axis="x", color="#dce5e7", linewidth=0.8)
    axes.spines[["top", "right", "left"]].set_visible(False)
    axes.tick_params(axis="y", length=0, pad=6)
    return figure
