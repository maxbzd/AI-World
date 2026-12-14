#!/usr/bin/env bash
# Run from the repository root. Keep the intermediate files outside the repo.
set -euo pipefail
city=${1:?Specify a city from regions.txt}
src=${2:?Specify a scratch directory}
here="$(cd "$(dirname "$0")" && pwd)"
read -r _ region box < <(awk -v id="$city" '$1==id {print}' "$here/regions.txt")
mkdir -p "$src"
cd "$src"
export LC_ALL=C
get() {
  if [[ ! -s "$2" ]]; then
    curl -fsSL --retry 4 "$1" -o "$2.partial"
    mv "$2.partial" "$2"
  fi
}
extract() {
  get "https://download.geofabrik.de/$2-190101.osm.pbf" "$1.osm.pbf"
  osmium extract -b "$3" "$1.osm.pbf" -o "$1.pbf" -O
}
seq() {
  osmium export "$1.pbf" -f geojsonseq -x print_record_separator=false -c "$here/${2:-osmium}.json"
}
extract "$city" "$region" "$box"
osmium tags-filter "$city.pbf" r/boundary=administrative -o "$city-adm.pbf" -O
osmium export "$city-adm.pbf" --geometry-types polygon -f geojsonseq -x print_record_separator=false -c "$here/osmium.json" | grep '"boundary":"administrative"' > "$city.geo"
seq "$city" | grep -E '"(building|highway|railway|landuse|natural|waterway|leisure|amenity|place)"' | grep -v '"type":"Point"' | gzip -1 > "$city.seq.gz"
if [[ "$city" == newyork ]]; then
  seq newyork parts | grep '"building:part"' >ny.geo
  extract nj north-america/us/new-jersey -74.14,40.61,-73.91,40.91
  seq nj | gzip -1 >nj.seq.gz
  for region in newyork nj; do
    seq "$region" piers | grep '"man_made":"pier"' > "$region-piers.geo"
  done
  if [[ ! -s census.csv ]]; then
    curl -fsSLG --retry 2 --max-time 40 'https://data.cityofnewyork.us/resource/uvpi-gqnh.csv' --data-urlencode '$select=tree_id,latitude,longitude,tree_dbh' --data-urlencode "\$where=latitude between 40.689 and 40.725 and longitude between -74.023 and -73.976 and status='Alive'" --data-urlencode '$limit=50000' --data-urlencode '$order=tree_id' -o census.csv.partial
    mv census.csv.partial census.csv
  fi
  get "https://s-media.nyc.gov/agencies/oti/DA_WISE_GML.zip" DA_WISE_GML.zip
fi
case "$city" in
  london) tiles="N51W001 N51E000";;
  newyork) tiles="N40W074 N40W075";;
  berlin) tiles=N52E013;;
  lviv) tiles="N49E023 N49E024";;
  warsaw) tiles="N52E020 N52E021";;
  prague) tiles="N49E014 N50E014";;
  tbilisi) tiles="N41E044 N41E045";;
  istanbul) tiles="N40E027 N40E028 N40E029 N41E027 N41E028 N41E029";;
esac
for s in $tiles; do
  get "https://s3.amazonaws.com/elevation-tiles-prod/skadi/${s:0:3}/$s.hgt.gz" "$s.gz"
done
python3 "$here/pack.py" "$PWD" "$city"

if [[ "$city" == newyork ]]; then
  python3 "$here/nyc3d.py" DA_WISE_GML.zip
  python3 "$here/life.py"
  python3 "$here/coverage.py"
fi
