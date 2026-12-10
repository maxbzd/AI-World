[out:json][timeout:60];
(
  way["building"](50.443,30.510,50.455,30.535);
  way["highway"~"motorway|trunk|primary|secondary|tertiary|residential|pedestrian"](50.443,30.510,50.455,30.535);
  way["natural"="water"](50.443,30.510,50.455,30.535);
  way["waterway"="riverbank"](50.443,30.510,50.455,30.535);
);
out geom tags;
