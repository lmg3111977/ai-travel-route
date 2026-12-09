# Ordering algorithm and per-leg travel mode/time for 3–7 places in Osaka/Tokyo at near-zero API cost

Research date: 2026-12-09. Tool budget limited (~17 calls); many vendor/licence pages could not be fully read (JS-rendered). Everything not confirmed from a primary source is marked unverified or put in Gaps.

## Q1. Ordering algorithm (open-path TSP, n ≤ 8, optional fixed start, asymmetric, multi-criteria)

### Takeaway
For 3–8 stops, exact search (brute-force permutations or Held-Karp DP) in plain Python is optimal and instant; OR-Tools adds a dependency without benefit at this size, though it does support distinct start/end nodes if the product later grows to multi-day or time windows.

### Cited Findings
- OR-Tools TSP workflow: build a distance matrix, register a cost callback, pick a first-solution heuristic (PATH_CHEAPEST_ARC), optionally guided local search with a time limit; the docs stress routing problems are "computationally intractable" so the default solver may not return the optimum — [Google OR-Tools TSP](https://developers.google.com/optimization/routing/tsp)
- OR-Tools supports different start and end locations by passing start/end vectors to the RoutingIndexManager instead of a single depot — [Google OR-Tools TSP](https://developers.google.com/optimization/routing/tsp)
- OR-Tools notes precomputing the distance matrix is more efficient than computing distances at solve time; its examples range 13–280 nodes (280 points solved in <1 s) — [Google OR-Tools TSP](https://developers.google.com/optimization/routing/tsp)

### Inferences
- (Standard CS knowledge, not sourced in this session) n=7 open path with free start → 7! = 5,040 permutations; n=8 → 40,320. Each evaluation is n−1 matrix lookups, so pure-Python brute force finishes in milliseconds. Held-Karp is O(n²·2ⁿ) ≈ 16k ops for n=8. Both handle asymmetric costs naturally (use cost[i][j] ≠ cost[j][i]).
- Fixed start: pin first element, permute the rest. Free end: simply don't add a return leg (open path). Free start + free end: iterate all permutations (or add a zero-cost dummy node in Held-Karp/OR-Tools).
- Because OR-Tools' heuristic search is not guaranteed optimal and exact enumeration is cheap at n≤8, OR-Tools is not worth adding now. It would only pay off with time windows, multi-day splitting, or n≳12.
- Multi-criteria: collapse to a single scalar per leg before ordering, e.g. `cost = minutes + α·walk_km + β·transfers + γ·fare_yen`, with α ("walking aversion") set by user preference. Since enumeration is exhaustive, any additive per-leg cost works; non-additive objectives (e.g. "total walking ≤ X km") can be checked per permutation as a hard filter.
- For a recommender (not a planner), ties within ~2–3 min are noise relative to the 2.4 min mean estimate error; a tie-breaker favouring fewer transfers / less walking is likely more meaningful to users than raw minutes.

### Gaps
- Did not find published practitioner write-ups (travel apps) describing their exact ordering objective; no citable evidence on what weights apps use.

## Q2. Per-leg mode choice (walk / rail / bus / taxi) and walking-aversion weights

### Takeaway
No authoritative published rule set was found; the current threshold approach (walk ≤1.2 km, else estimated rail, pick min) is reasonable, and should be expressed as a generalized-cost comparison per leg rather than a hard distance cut.

### Cited Findings
- NAVITIME's own transit API is "based on estimated time developed independently by NAVITIME JAPAN, not actual timetable data" for train route search (i.e., a major Japanese provider also uses estimated times in its API product) — [RapidAPI NAVITIME Route(totalnavi)](https://rapidapi.com/navitimejapan-navitimejapan/api/navitime-route-totalnavi)

### Inferences
- Recommended rule: for each leg compute candidates {walk, rail-estimate, (taxi-estimate)} and choose min of generalized cost `t_walk·w_walk + t_ride + t_wait + transfers·penalty + fare/VoT`. "Walking aversion" = w_walk multiplier (e.g. 1.0 normal, 1.5–2.0 averse) — values are a design choice, not sourced.
- Taxi: in Osaka a taxi estimate can be modelled as road distance/speed + flag fare; offer it only when rail generalized cost is much worse (e.g. no station near either end, or ≥2 transfers for a short distance) or when the user flags mobility/luggage. Unsourced design suggestion.
- Bus is hard to estimate without timetable data (headways vary widely); without GTFS for Osaka City Bus, omit bus or show it only as an informational alternative.

### Gaps
- No primary source found for walk-threshold rules used by Google Maps / NAVITIME / Jorudan apps, or for studies on Japanese tourists' walking tolerance.

## Q3. Japan transit data sources (status 2025–2026, price, licence, coverage)

### Takeaway
Free schedule-based data exists for Tokyo (via ODPT) but no Osaka major rail operator was found in the ODPT catalogue; commercial APIs (Ekispert, NAVITIME) have free/trial tiers but production pricing is quote-based or unverified; Google Routes transit coverage for Japan could not be confirmed from the docs (user's own test: empty).

### Cited Findings
- ODPT (公共交通オープンデータセンター) started 2019-05-31; registration is free on developer.odpt.org; covers rail, bus, air, ferry, bike-share; usage conditions are on the developer site — [ODPT](https://www.odpt.org/)
- ODPT news as of 2026-12: new members joining (e.g. Sukumo City 2026-12-09); JR East station-interior data for 6 stations (Tokyo, Shinjuku, Shibuya…) released 2026-10-26 via the Open Data Challenge — [ODPT](https://www.odpt.org/)
- ODPT CKAN has 140 organizations; JR East (8 datasets) and Yurikamome (5) are listed; page 1 showed no Kansai operator — [ckan.odpt.org organizations](https://ckan.odpt.org/organization/)
- Searching CKAN for "大阪" returned only one dataset: Hankyu Ferry GTFS under 「公共交通オープンデータ基本ライセンス」 — no Osaka Metro, JR West, Hankyu/Hanshin/Keihan/Kintetsu/Nankai railway or Osaka City Bus — [ckan.odpt.org search 大阪](https://ckan.odpt.org/dataset?q=%E5%A4%A7%E9%98%AA)
- Tokyo Metro train GTFS-JP feed is registered on Transitland — [Transitland feed f-tokyometro](https://www.transit.land/feeds/f-tokyometro~data~tokyometro~train~gtfs~jp)
- Toei bus and Toei subway data began being provided via ODPT in May 2019 — [Tokyo Metropolitan Government 2019-05-31](https://www.metro.tokyo.lg.jp/documents/d/tosei/20190531_02)
- Kyoto City Bus GTFS published via ODPT (example of Kansai bus data on ODPT) — [Impress Internet Watch](https://internet.watch.impress.co.jp/docs/news/1564732.html)
- Osaka Metro's commercial data product is a turnstile-based ridership "Station Report" (not timetable/GTFS) — [e-Stat big data portal](https://www.e-stat.go.jp/bigdataportal/dataintro/180)
- MLIT published GTFS-JP (static spec) v4.0 in March 2026; a national list of published GTFS/bus-format open data is maintained by Asahikawa KOSEN (Shimada) — [MLIT doc](https://www.mlit.go.jp/sogoseisaku/transport/content/001981067.pdf) (summarised via search snippet; not read in full)
- Ekispert (駅すぱあと) API plans: Free ¥0 (rail/air info + simple route search, via application form, limits not stated); request-pack purchase 5,000 req ¥5,500 / 10,000 ¥11,000 / 20,000 ¥22,000 (via Amazon); Standard = initial fee + pay-per-request (amounts not published, 90-day free trial); Enterprise = quote. Contracts per domain. Page does not say whether Free may be used in production — [Ekispert API plans](https://api-info.ekispert.com/plan/)
- Ekispert API released an MCP server 2026-01-15 and added range search (範囲探索) in a 2026-09 update — [BCN 2026-01-16](https://www.bcnretail.com/news/detail/20260116_590264.html); [BCN 2026-09-07](https://www.bcnretail.com/news/detail/20260907_658814.html)
- NAVITIME Route(totalnavi) on Rakuten RapidAPI: /route_transit (door-to-door transit+walk with fares), /shape_transit, /fare_table, /fare_comparison; bus search not offered via RapidAPI; train times are NAVITIME's estimates, not actual timetables — [RapidAPI NAVITIME](https://rapidapi.com/navitimejapan-navitimejapan/api/navitime-route-totalnavi). RapidAPI freemium plans require a credit card even for free tier — [RapidAPI docs](https://docs.rapidapi.com/v2.0/docs/api-pricing)
- Google Routes API transit: supports TRANSIT mode with no intermediate waypoints, departure/arrival window −7 to +100 days, fare returned only if all steps' fares known; docs read did not list per-country transit coverage — [Google transit-route](https://developers.google.com/maps/documentation/routes/transit-route); coverage page fetched did not show a Japan row for transit — [Routes coverage](https://developers.google.com/maps/documentation/routes/coverage)
- OpenTripPlanner deployments page lists no Japanese deployment (Europe, North America, Iceland) — [OTP Deployments](https://docs.opentripplanner.org/en/latest/Deployments/)

### Inferences
- Osaka: schedule-based self-hosted routing (OTP2/R5/MOTIS) is blocked mainly by data, not software — without open GTFS for Osaka Metro, JR West and the five big private railways, a router would be missing most of the network. The in-house estimator (2.4 min mean error) is likely as good as achievable for free in Osaka today.
- Tokyo: ODPT + Tokyo Metro/Toei GTFS make a schedule-based approach feasible later, but JR East/private railway timetable coverage must be checked per operator (only partial evidence found).
- Commercial fallback: Ekispert request-pack (¥1.1 per request) is the only verified concrete price; with precomputed matrices, one-off batch purchases could be cheap, but licence terms on storing results were not verified — must ask vendor before caching.
- Google transit in Japan: user test returned empty; I could not find a doc statement either way — treat as unsupported for planning, and don't rely on it.

### Gaps
- ODPT licence text (基本ライセンス vs Challenge-limited licence; commercial use; storage) — developer.odpt.org pages are JS-rendered and could not be read. Unverified.
- Whether Osaka Metro / JR West / Hankyu / Keihan / Kintetsu / Nankai / Hanshin publish GTFS anywhere (own sites, other portals) in 2026 — not found; only CKAN page 1 of 7 and "大阪" search checked.
- NAVITIME RapidAPI free-tier quota and prices — not visible in fetched content.
- Jorudan API, HERE/TomTom/Mapbox transit coverage of Japan — not researched within budget.
- OTP2/R5/MOTIS memory requirements on Cloud Run — not read.

## Q4. Precompute offline matrix vs live calls; storage/licence

### Takeaway
Precomputing a place×station or place×place matrix offline from open data (OSM/Overture stations + own estimator, or a self-run walking router) is the right approach; Google results must not be stored, so Google walking legs should stay live and cached only within terms.

### Cited Findings
- OR-Tools docs recommend precomputing the distance matrix rather than computing at solve time — [OR-Tools TSP](https://developers.google.com/optimization/routing/tsp)
- ODPT-hosted datasets carry the 「公共交通オープンデータ基本ライセンス」 label (e.g. Hankyu Ferry), implying a standard licence exists for derived use — [ckan.odpt.org](https://ckan.odpt.org/dataset?q=%E5%A4%A7%E9%98%AA) (terms text itself unverified)

### Inferences
- Storage math (not sourced): 3,000 places × 352 stations ≈ 1.06 M cells; storing walk-minutes as uint8/uint16 is ~1–2 MB — trivially small. A full 3,000² place matrix is 9 M cells (~18 MB uint16), still fine, but place×station (top-k nearest, k=3–5) plus a station×station rail matrix (352² ≈ 124k) is smaller and composes exactly like the current estimator.
- Walking times for the matrix could come from a self-run OSRM/Valhalla foot profile on OSM Japan extract (offline batch, not on Cloud Run) to replace live Google walking calls — licence ODbL on OSM-derived data requires attribution. Feasibility not verified this session.
- Project rule (D-025) already limits Google storage to place_id + 30-day coordinates; Routes walking results should not enter the precomputed matrix.

### Gaps
- No measured accuracy comparison of OSRM/Valhalla walking vs Google walking in Osaka found.

## Q5. Accuracy of simple estimates vs schedule-based routing; when it matters for a recommender

### Takeaway
The current 2.4 min mean error is small relative to dwell time at each place and to typical inter-stop legs (10–30 min); for ordering 3–7 places, schedule accuracy rarely changes the optimal order, so improving data sources is low priority for Osaka.

### Cited Findings
- A major Japanese routing vendor (NAVITIME) itself exposes estimated (non-timetable) train times in its API product — [RapidAPI NAVITIME](https://rapidapi.com/navitimejapan-navitimejapan/api/navitime-route-totalnavi)
- Google warns transit schedule predictions far in advance may be inconsistent — [Google transit-route](https://developers.google.com/maps/documentation/routes/transit-route)

### Inferences
- Since the product is not timed (no clock schedule), headway/waiting variance averages out; what matters is relative ranking of legs. Accuracy matters most when (a) two orderings differ by < ~5 min (then prefer fewer transfers/walking), (b) legs involve low-frequency lines (e.g. some JR/private branch lines, Yumeshima extension of Chūō Line opened Jan 2025 — [Wikiwand Osaka Metro](https://wikiwand.com/en/articles/Osaka_Metro)), or (c) bus-only areas.
- Suggested validation: extend the 10-leg Google Maps web comparison to ~30 legs including private-railway and cross-operator legs; if error stays ≤3–4 min, keep the estimator.

### Gaps
- No academic/benchmark source found comparing heuristic rail-time estimates with RAPTOR/timetable routing in Japanese cities.
