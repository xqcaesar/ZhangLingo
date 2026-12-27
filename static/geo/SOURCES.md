# Map data for Dispatch

Made with [Natural Earth](https://www.naturalearthdata.com/). The underlying vector and raster datasets are [in the public domain](https://www.naturalearthdata.com/about/terms-of-use/).

* The [1:50m Admin 0 countries layer](https://www.naturalearthdata.com/downloads/50m-cultural-vectors/50m-admin-0-countries-2/) provides the land mask and boundaries. Dispatch uses [the version with boundary lakes removed](https://naturalearth.s3.amazonaws.com/50m_cultural/ne_50m_admin_0_countries_lakes.zip), release 5.1.1.
* The [1:50m Shaded Relief Basic layer](https://www.naturalearthdata.com/downloads/50m-raster-data/50m-shaded-relief/) provides the [terrain shading](https://naturalearth.s3.amazonaws.com/50m_raster/SR_50M.zip).

The local `atlas.webp` is a lossless 4096 × 2048 equirectangular data texture. Red encodes the land mask, green combines shaded relief with a slight variation between countries, and blue encodes boundary coverage. The globe samples these values using an inverse orthographic projection and applies its own colors and lighting.

Natural Earth generalizes boundaries at this scale and defaults to de facto control. The map is for geographic orientation. Neither boundaries nor the simulated lighting represent live conditions.
