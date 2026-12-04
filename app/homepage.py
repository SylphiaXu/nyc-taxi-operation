"""Presentation-only homepage using the shared TLC zone geometry."""

from functools import cache
from html import escape
from itertools import groupby
import json
from pathlib import Path
import re

import streamlit as st


ASSETS = Path(__file__).with_suffix("")
BOUNDARIES = ASSETS.parent.parent / "data" / "reference" / "taxi_zones.geojson"
BOROUGH_COLORS = {
    "Bronx": "#b6dfd6",
    "Brooklyn": "#65b8ab",
    "Manhattan": "#9ed6cc",
    "Queens": "#85c8ba",
    "Staten Island": "#4c9e95",
}


def _rings(geometry):
    coordinates = geometry["coordinates"]
    if geometry["type"] == "Polygon":
        return coordinates
    return [ring for polygon in coordinates for ring in polygon]


def _zone_paths():
    features = json.loads(BOUNDARIES.read_text(encoding="utf-8"))["features"]
    all_rings = [_rings(feature["geometry"]) for feature in features]
    longitudes, latitudes = zip(*(point for rings in all_rings for ring in rings for point in ring))
    west, east = min(longitudes), max(longitudes)
    south, north = min(latitudes), max(latitudes)
    # Match the padding and extent of the handoff's 570 × 490 coverage card.
    scale_x, scale_y = 452 / (east - west), 450 / (north - south)

    paths = []
    for feature, rings in zip(features, all_rings):
        props = feature["properties"]
        borough = props["borough"]
        outline = []
        for ring in rings:
            projected = (
                f"{59 + (lon - west) * scale_x:.1f},{20 + (north - lat) * scale_y:.1f}"
                for lon, lat in ring
            )
            outline.append("M" + "L".join(point for point, _ in groupby(projected)) + "Z")
        title = escape(f"{props['zone_name']} · {borough}")
        paths.append(
            f'<path class="taxi-zone" data-borough="{escape(borough)}" '
            f'd="{"".join(outline)}" fill="{BOROUGH_COLORS[borough]}" fill-rule="evenodd">'
            f"<title>{title}</title></path>"
        )
    return "".join(paths)


@cache
def _homepage_html():
    markup = (ASSETS / "content.html").read_text(encoding="utf-8")
    markup = markup.replace("{{taxi_zones}}", _zone_paths())
    # st.html sanitizes standalone SVG elements. Restore trusted SVG from the
    # checked-in template and the escaped TLC zone labels after it mounts.
    svg_markup = []

    def retain_svg(match):
        svg_markup.append(match.group())
        return f'<span data-home-svg="{len(svg_markup) - 1}"></span>'

    markup = re.sub(r"<svg\b.*?</svg>", retain_svg, markup, flags=re.DOTALL)
    assets = json.dumps(svg_markup).replace("<", "\\u003c")
    styles = (ASSETS / "homepage.css").read_text(encoding="utf-8")
    script = (ASSETS / "homepage.js").read_text(encoding="utf-8")
    return f"<style>{styles}</style>\n{markup}\n<script>{script.replace('/* HOME_SVG */ []', assets)}</script>"


def render_homepage():
    """Render the homepage in the Streamlit Home route."""
    st.html(_homepage_html(), unsafe_allow_javascript=True)
