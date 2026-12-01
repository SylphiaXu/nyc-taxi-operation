"""Export the NYC TLC taxi-zone shapefile as WGS84 GeoJSON."""

import argparse
import json
from pathlib import Path

import shapefile
from pyproj import Transformer


REFERENCE = Path(__file__).resolve().parents[1] / "data" / "reference"
BOUNDARIES = REFERENCE / "taxi_zones" / "taxi_zones.shp"
GEOJSON = REFERENCE / "taxi_zones.geojson"


def project_polygon(polygon, transformer):
    rings = []
    for index, ring in enumerate(polygon):
        x, y = zip(*ring)
        longitude, latitude = transformer.transform(x, y)
        coordinates = [[round(lon, 7), round(lat, 7)] for lon, lat in zip(longitude, latitude)]
        # GeoJSON exterior rings run counterclockwise and holes run clockwise.
        if shapefile.is_cw(coordinates) != (index > 0):
            coordinates.reverse()
        rings.append(coordinates)
    return rings


def export_geojson(boundary_path=BOUNDARIES, output_path=GEOJSON):
    transformer = Transformer.from_crs(2263, 4326, always_xy=True)
    features = []
    with shapefile.Reader(str(boundary_path)) as boundaries:
        for item in boundaries.iterShapeRecords():
            zone_id = int(item.record["LocationID"])
            if not 2 <= zone_id <= 263:
                continue

            geometry = item.shape.__geo_interface__
            coordinates = geometry["coordinates"]
            if geometry["type"] == "Polygon":
                coordinates = project_polygon(coordinates, transformer)
            else:
                coordinates = [project_polygon(polygon, transformer) for polygon in coordinates]

            features.append({
                "type": "Feature",
                "id": zone_id,
                "properties": {
                    "zone_id": zone_id,
                    "zone_name": item.record["zone"],
                    "borough": item.record["borough"],
                },
                "geometry": {"type": geometry["type"], "coordinates": coordinates},
            })

    features.sort(key=lambda feature: feature["id"])
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="\n") as output:
        json.dump({"type": "FeatureCollection", "features": features}, output,
                  ensure_ascii=False, separators=(",", ":"))
        output.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=BOUNDARIES)
    parser.add_argument("--output", type=Path, default=GEOJSON)
    args = parser.parse_args()
    export_geojson(args.input, args.output)


if __name__ == "__main__":
    main()
