# The Daily Gnar

Ski-weather guidance, snow depth, terrain, and driving reports for Crystal Mountain, Stevens Pass, and Whistler Blackcomb. GitHub Actions is scheduled to check every live source at 17 minutes past each hour and publish one shared dashboard snapshot. This uses public GitHub Pages, standard runners for this public repository, and the non-commercial Open-Meteo endpoint.

## Publish

1. Open [Settings → Pages](https://github.com/imthil/pnw-ski-intelligence/settings/pages). Under **Build and deployment → Source**, select **GitHub Actions**.
2. Open [Refresh and publish ski forecast](https://github.com/imthil/pnw-ski-intelligence/actions/workflows/pages.yml), select **Run workflow**, choose **main**, and confirm. Once the job succeeds, open [the dashboard](https://imthil.github.io/pnw-ski-intelligence/).
3. Optional. In [Actions secrets](https://github.com/imthil/pnw-ski-intelligence/settings/secrets/actions), select **New repository secret**, name it `GEMINI_API_KEY`, and paste a Gemini API key from a Google AI Studio project on the free tier with billing disabled. The key is used only during the workflow, in an HTTP header. Leave the secret unset for deterministic output.

The refresh and deployment run together. Open the check time in the header to see coverage for each source and the latest model cycles reported by Open-Meteo. Each source can have a different observation, report, or model release time. A new dashboard check may use the same forecast run if the provider has yet to publish the next one. Cycle metadata describes provider availability. The forecast endpoints do not identify the exact cycle behind each point response. [Open-Meteo model updates](https://open-meteo.com/en/docs/model-updates).

The schedule has a second checkpoint at 47 minutes past each hour. Both scheduled checkpoints skip fetching when the published snapshot is less than 50 minutes old. Pushes and manual runs refresh on demand. Temporary public feed connection errors and selected server errors get one retry. A failed refresh process gets one more attempt before the run fails and the previous site remains published. Under each [Actions run](https://github.com/imthil/pnw-ski-intelligence/actions/workflows/pages.yml), the **Artifacts** section retains the freshness decision, retry messages, and coverage counts for 14 days.

GitHub can [delay or drop scheduled runs](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule). Both checkpoints depend on the same GitHub scheduler. The header and hourly forecast features flag checks older than 2½ hours. Observations and official reports also have source-specific freshness limits described below.

## Forecast interpretation

The header offers Metric and Imperial display units, remembered in the current browser. The switch updates snowfall, temperature, wind, elevation, thresholds, and snow maps without changing the forecasts or probabilities. Agency notices retain their original units.

- Open-Meteo supplies one GFS Ensemble Seamless model at explicitly chosen representative elevations. The updater pairs series by member ID, including the control member, and requires at least 20 members with every hour needed for the test. The displayed fraction provides the numerator and denominator. These are raw model frequencies.
- For each day, powder means 15 cm or more over the preceding 24 hours ending at 8 a.m. and a high no greater than 0°C from 9 a.m. to just before 4 p.m. Favorable means at least 5 cm, a high no greater than 2°C, and peak sustained 10 m wind no greater than 40 km/h in the same ski-hours window. These editorial thresholds are weather proxies. Model elevation and wind resolution limit precision.
- Daily and seven-day snow ranges are the 10th to 90th percentiles of complete member totals. The seven-day total uses seven complete local calendar days starting tomorrow. The storm indicator finds the 12-hour window with greatest median snowfall within those dates, requiring a median of at least 5 cm. Temperature, peak wind and freezing level in the table are medians of each eligible member's daytime high, peak sustained wind and median freezing elevation respectively.
- Weekend odds count the same members across both local days and ask whether either day qualifies. The next complete Saturday and Sunday are compared by favorable share and then powder share. A resort must have current data for both days, and all three resorts must be comparable before a leader appears.
- NWS grid forecasts and Environment and Climate Change Canada's Whistler village bulletin appear separately from ensemble metrics and have their own issue times. Open-Meteo's retrieval time is shown because this endpoint does not expose a model initialization timestamp. Retained data are labeled stale without changing their source timestamp. An empty first snapshot shows unavailable. Stale ensemble guidance is excluded from ranking.
- Gemini can rewrite the short weather comparison during the 13 UTC refresh. Calculations and resort ranking are always deterministic. Other refreshes and refreshes without a usable Gemini response use the built-in summary.

Sources: [Open-Meteo Ensemble API](https://open-meteo.com/en/docs/ensemble-api), [NWS API](https://www.weather.gov/documentation/services-web-api), [ECCC Whistler bulletin](https://weather.gc.ca/data/forecast/fpcn11.cwvr.html). The dashboard links directly to official resort and highway reports.

Each resort's daily forecast links to [Windy.com's model comparison](https://community.windy.com/topic/7930/tutorial-how-to-compare-all-forecast-models-for-a-specific-location) at the same latitude and longitude. View differences in forecast timing, wind and temperature there. Windy serves that comparison on its own site. The dashboard's scheduled forecast and model-member odds use the sources above.

## Shredders Here 🤘

The header badge estimates how many visitors were active in the last five minutes. It refreshes each minute while the dashboard is visible. The free Stats4U badge uses an image and a visit heartbeat. The dashboard sends no page URL or referrer and skips counting browsers that send Global Privacy Control or Do Not Track. Stats4U processes routine connection data and keeps detailed counter reports private. A dash marks an unavailable count. If the image fails to load, the badge links to the read-only counter and stops polling for that page visit. The link can still be blocked when the browser blocks the provider itself. [Stats4U privacy policy](https://www.stats4u.net/en/privacy).

## Snow maps

Open **Snow map** inside a resort's daily forecast for modeled **New snow** (a 24-hour accumulation) and **Snow depth** (snow on the ground at the beginning of that window). The map refreshes with the hourly workflow. Its time window and any retained status are shown in the panel. The layer buttons switch the map and scale, and selecting a square reveals its estimate.

The workflow queries 49 public [Open-Meteo forecast](https://open-meteo.com/en/docs) sample points per resort. Washington uses NOAA RRFS CONUS at roughly 3 km spacing and Whistler uses ECCC HRDPS at roughly 2.5 km. If the regional model is unavailable, the workflow tries NOAA GFS at its coarser 13 km spacing, with the model and spacing shown on the map. The squares summarize nearest model points without elevation downscaling. They represent regional forecast estimates, not measurements of a trail or snow stake. Snowfall hours are added in centimeters, and instantaneous snow depth is converted from meters to centimeters. Open-Meteo data are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The geographic map uses [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

The companion links open Windy's own New snow and Snow depth layers for that resort. Windy serves them on its website. The dashboard snow overlays use the open forecast sources listed above.

## Measured snow depth

The mountain cards show total snow on the ground, the observation time and elevation, and the change since the same local date one week earlier. **View season history** charts the latest available observation from each local date since October 1, with gaps for missing dates. The chart includes a daily readings table. The first refresh seeds recent days from the source and later refreshes preserve the growing season trace. The published snapshot can restore the history after a cache eviction. Values older than 36 hours or held after an upstream failure are labeled **Last known**. Readings outside 0–600 cm are discarded. The observations are provisional, and depth varies across a mountain.

Sources are [NWAC Green Valley](https://nwac.us/weather/stations/crystal-mt-green-valley) at 1,899 m, [NWAC Brooks Chair](https://nwac.us/weather/stations/stevens-pass-brooks) at 1,463 m, and the [Whistler Blackcomb resort snow report](https://www.whistlerblackcomb.com/the-mountain/mountain-conditions/snow-and-weather-report.aspx) for the Pig Alley plot at 1,650 m. Whistler’s recent daily base-depth history comes from the [Whistler Peak archive of the resort report](https://whistlerpeak.com/snow/history/). The dashboard compares observations from the same source series, and the snow map remains a regional model layer.

## Pacific Storm Watch

The hourly panel uses [NOAA NDBC standard meteorological observations](https://www.ndbc.noaa.gov/faq/measdes.shtml) at Cape Elizabeth and West Washington for Crystal and Stevens, and La Perouse Bank and South Nomad for Whistler. It looks for a pressure low with a preceding three-hour drop of at least 1.8 hPa, a following three-hour rebound of at least 1 hPa, and onshore wind of at least 5 m/s near the low. It compares each passage against the same signal and location in a [fixed earlier Open-Meteo GFS run](https://open-meteo.com/en/docs/single-runs-api). The match requires readings within nine hours and 8 hPa, and it excludes close alternative matches. The panel calls out offsets of at least three hours and marks disagreement between buoys. The panel considers buoy readings current for three hours and the bundled snapshot current for 2½ hours.

The latest hourly GFS supplies the resort's wettest 12-hour window over the next 48 hourly periods, with a minimum of 4 mm liquid equivalent. The freezing-level range covers its forecast wet hours. Coastal moisture is modeled eastward vapor transport in the 925–700 hPa layer, in kg/(m·s), rather than full-column IVT. Buoy timing describes the offshore passages. The panel's resort forecast uses the latest model timing and the site's published ensemble totals and odds continue to use ensemble members.

The fresh-snow rating applies to that storm window at the resort forecast elevation. **Good** means at least 5 cm of modeled snow with the freezing level staying more than 150 m below the forecast elevation. **Poor** means less than 2 cm or no qualifying precipitation window. **Mixed** covers the remaining cases, including moderate totals and a freezing level approaching the forecast point. Available totals without a freezing level can still be mixed or poor. Missing forecast snowfall shows **Outlook unavailable**. The panel lists the buoy timing summary and leaves the readings in an expandable section.

The separate `data/storm-watch-verification.json` archive holds up to a year of timestamped GFS and experimental timing-shift forecast cases plus raw NWAC 24Sno and Whistler report readings. An experimental shift requires a coastal buoy match, applies only to the research copy, and is capped at six hours. The archive preserves the first complete case per resort, 24-hour window, and six-hour issue bucket. Board resets and resort report timestamps may differ from a forecast window. Keep raw reports separate from verified 24-hour observations. The evaluator matches exact windows and reports mean absolute error, lead time and sample count. Use held-out storm periods before assigning predictive skill.

```sh
python3 -m scripts.evaluate_storm_watch data/storm-watch-verification.json verified-observations.csv
```

The CSV columns are `resort,start_at,end_at,new_snow_cm,source`. Timestamps require offsets and must span exactly 24 hours. Resort IDs are `crystal`, `stevens`, and `whistler`.

## Lifts and runs

The dashboard counts lifts marked open and downhill runs marked open in each resort's four standard difficulties. It lists scheduled lifts separately. The section uses Crystal's [MtnPowder resort feed](https://mtnpowder.com/feed/) and the official terrain boards for [Stevens Pass](https://www.stevenspass.com/the-mountain/mountain-conditions/lift-and-terrain-status.aspx) and [Whistler Blackcomb](https://www.whistlerblackcomb.com/the-mountain/mountain-conditions/terrain-and-lift-status.aspx). Terrain parks and Nordic trails are outside the four-grade totals. An empty reporting board shows dashes. If a source fails, its last snapshot is labeled **Last known**. The same label appears after 2½ hours without a check or when the resort timestamp is over 24 hours old. Each card links to the official report for current operations.

## Driving coverage

- The public [WSDOT Mountain Pass Reports feed](https://data.wsdot.wa.gov/arcgis/rest/services/TravelInformation/TravelInfoMtPassReports/FeatureServer/0) supplies road surfaces, road weather and directional restrictions. Crystal shows the Greenwater approach first, with Chinook Pass as a separate east-side report. Stevens shows the US 2 summit report. The feed sometimes omits the agency report time. The dashboard shows when it retrieved each report, clearly labels missing agency times, and links to official pass pages.
- [DriveBC Open511](https://api.open511.gov.bc.ca/help), from the Government of British Columbia, supplies currently published Highway 99 road conditions, closures and other notices in the Sea to Sky corridor from Horseshoe Bay to Whistler. A notice may apply to scheduled work. See its timing details and the DriveBC map. An empty list means the feed returned no events for the segment.
- If a feed fails, its retained snapshot is marked stale and retains its previous check time. A report also becomes stale after 2½ hours without a successful check, or after 12 hours when WSDOT provides an agency timestamp. Agency links stay visible in all states. The dashboard covers the named segments and pass reports. Consult the official maps for the full route.

## Local checks

```sh
python3 -m unittest discover -s tests -v
node --check assets/app.js
python3 -m http.server 8000
```

To replace the local empty snapshots with live data, run `python3 -m scripts.refresh_dashboard` with network access.
