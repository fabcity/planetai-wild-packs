# nmc

One Chinese city's national weather station, its official forecast for the next two days, and the warnings in force
for the city, from the public pages of China's National Meteorological Centre (中央气象台, nmc.cn). I wrote it for the
two nodes we are setting up in Shenzhen, and it works the same in Shanghai.

The node's own forecast reads BMKG, which covers only Indonesia, and Open-Meteo, which is a model. This adds what
China's weather service measures and says.

## What it reads

Two calls every 30 minutes, the ones nmc.cn's own pages make:

- `/rest/weather?stationid=<code>`: the station's last 24 hours, hour by hour (air temperature, humidity, pressure,
  wind and rain in the last hour), and the seven-day forecast. Pressure is stored in kPa and wind in km/h, like the
  node's own sensors. The hours are stamped in China time and stored in UTC.
- `/rest/findAlarm?province=<the station's province>`: the warnings in force. The pack keeps the ones that name the
  station's city and stores how many there are and the highest colour (1 blue, 2 yellow, 3 orange, 4 red). Each one's
  title, in Chinese and in short English, is in the sensor's meta.

One sensor, `nmc`, as `kind: portal` and `scale: region`, with no coordinates because the pages give none. It shows as
its own section on Now, with air and humidity as readouts under Heat. The forecast for tomorrow and the day after is
its line in Next days, in English, Spanish and Indonesian, for example "heavy rain, then thunder showers · 16–25 °C ·
34.2 mm (NMC)". A weather word the pack does not know stays in Chinese.

## Settings

```
NMC_STATION=         # the code nmc.cn gives the city: AhpEU Shenzhen, WwcJd Shanghai. Blank reads NODE_CITY for
                     # shenzhen, shanghai, beijing, guangzhou
```

Another city's code is in `http://www.nmc.cn/rest/province/<province code>` (AGD Guangdong, ASH Shanghai).

It needs `PACKS_ALLOW_CODE=1` and node v0.91 or later (for the line in Next days).

## Where the data goes

The pages publish no licence and no terms, so every channel is `role: private`. The node's page, readouts, sections
and Next days use them. The daily export, a parent's aggregates, the report bundle and agents never see them.

## What it does not know

- These pages are not a documented API. They answer only a request that looks like a browser coming from nmc.cn,
  so the pack sends those headers. If the centre changes them, the pack stops getting data and logs it. It never
  raises an alert about it.
- One station per city, and the pages do not say where it stands.
- The forecast comes by day and by night, so it is a line of text and stores no readings. The node's hourly
  forecast stays Open-Meteo.
- A warning counts when its title names the city. A district office's warning names the city too, so in Shanghai a
  gale warning for Baoshan or Chongming counts as Shanghai's.
- No thresholds of its own. A warning shows on the page and the pack sends no alert for it.

## Licence

The code is Apache-2.0. The data is the National Meteorological Centre's, published on its public pages with no
licence stated, and credited as "National Meteorological Centre, China Meteorological Administration (中央气象台),
nmc.cn". It stays on the node.
