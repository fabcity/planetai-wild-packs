# cnemc

The official air stations of one Chinese city, every hour, from the public live page of China's National
Environmental Monitoring Centre (中国环境监测总站, CNEMC). I wrote it for the two nodes we are setting up in Shenzhen,
and it works the same in Shanghai or any other city the centre covers.

Without it, a node in China has the CAMS model for outside air and nothing measured. The government runs a dense
network there: 15 stations in Shenzhen, 19 in Shanghai. This puts them beside the house's own sensors.

## What it reads

One call every 30 minutes to `air.cnemc.cn:18007`, the call the centre's own page makes. For each station of the city:
PM2.5, PM10, ozone (the hour and the 8-hour mean), NO2, SO2, CO and China's AQI, with the station's coordinates.
The stations publish once an hour, stamped in China time, and the pack stores them in UTC.

Three kinds of sensor, all `kind: portal` and `scale: region`, so they stay out of the room, yard and ring medians:

- `cnemc-<code>`, each station as published.
- `cnemc-nearest`, the station nearest the node within `CNEMC_RADIUS_KM` (15 by default), under one id so the page can
  show it. Its distance is in whole km, from the middle of the node's cell, never from the house.
- `cnemc-city`, the middle of the city's stations that hour, for PM2.5, PM10, ozone, NO2 and the AQI.

A station that publishes `<3` is below what its analyser can tell apart. The pack stores nothing for it, because 3 is a
number the station never gave. For the city's middle it still counts as below 3, because in clean air most stations
say so and leaving them out would put the middle among the dirtier few. When the middle itself is below the limit,
the city gets no PM2.5 that hour and its meta says `"below": {"pm25": "<3"}`.

It shows as its own section on Now, and two readouts sit under Air.

## Settings

```
CNEMC_CITY=          # the city as the centre writes it, with 市: 深圳市, 上海市. Blank reads NODE_CITY for
                     # shenzhen, shanghai, beijing, guangzhou, hangzhou, chengdu, wuhan, xian, nanjing, chongqing
CNEMC_RADIUS_KM=15
```

It needs `PACKS_ALLOW_CODE=1` and node v0.93.0 or later (for the cell's middle that distances are measured from).

## Where the data goes

The page publishes no licence and no terms, so every channel is `role: private`. The node's page, readouts and
sections use the readings. The daily export, a parent's aggregates and the report bundle never carry them.

## What it does not know

- The page is not a documented API. It answers only a request that looks like a browser, so the pack sends a
  browser's user-agent. If the centre changes the page, the pack stops getting data and logs a line: the request
  failing, or stations coming back that it cannot read. A renamed pollutant field stops that pollutant with no
  log line. It never raises an alert about any of it.
- The live hour only, as the page shows it. Nothing older is read.
- No thresholds of its own and no alerts. Other people's stations never drive an alert on a node.
- No history. It starts storing when it is turned on.
- From outside China the page answers too, but slowly (about 2 s).

## Licence

The code is Apache-2.0. The data is CNEMC's, published on its public page with no licence stated, and credited as
"China National Environmental Monitoring Centre (中国环境监测总站), air.cnemc.cn". It stays on the node.
