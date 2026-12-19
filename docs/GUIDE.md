# Guide to the measures and charts

This page explains what each number, map and chart on the dashboard shows. It is written in
Markdown in `docs/GUIDE.md` and turned into the dashboard's **Guide** tab when the site is built.

Headings marked like `{#sdii}` are linked to the dashboard: the first paragraph under such a
heading is also shown as the short explanation next to that measure on the Maps, Stations and
Coherence tabs. Edit the paragraph here and rebuild the site (`python run.py site`) to change both.

## Words used throughout

### Reference period {#reference}

The years each value is compared with: 2000–2025 by default (`analysis.baseline` in
`config/config.yaml`). The current year is never part of its own reference. The same calendar
dates are used in every year, so a period of 26 October days is compared with the same 26 days in every other year.

### Typical {#typical}

The median over the reference period, for the same station and the same dates. Half of the
reference years were above it and half below. It is not Environment and Climate Change Canada's
official 1991–2020 climate normal.

### Period {#window}

The dates everything is computed and ranked for: from the start date to the end date
(`analysis.start_date` and `analysis.end_date`, or `--start-date` and `--end-date`). Wet days, dry
spells, intensity and the driest 30/45 days are all measured inside it. A period may cross January 1
(for example November 1 to February 15); each winter is then labelled by the year it ends in, so
"2025–26" is the season that ended in 2026.

### Highlighted sub-period {#focus}

An optional stretch inside the period (`analysis.focus_start` / `focus_end`, or `--focus-start` /
`--focus-end`), shaded on the charts and ranked on its own, to see how part of a season contributed
to the whole. Without one, only the period is shown.

### Season start {#season}

Where the accumulation charts begin (`analysis.season_start`, September 1 by default): the last
season start on or before the period start. The period is then seen against the season so far, and a
switch on the chart accumulates from the period start instead.

### Rank {#rank}

Where the current year falls among the reference years plus itself. "3rd driest of 27" means two
of the 26 reference years were drier. Ties share a rank. A rank only says "since the start of the reference
period" (or since the stated year); it is not a record unless the full station history is checked.

### % of typical {#pct}

The current value divided by the reference-period median, as a percentage. 50% means half the
typical amount.

### SPI {#spi}

Standardized Precipitation Index: the current total converted to a z-score through a gamma
distribution fitted to the reference years (with a separate probability of zero). −1 is about the
driest 16% of years, −2 about the driest 2%.

### Return period {#rp}

How often a total this low would be expected, in years, from the fitted gamma distribution
(with a bootstrap interval). Values far beyond the length of the record are extrapolation and
are shown as "beyond data".

### Tier and provisional {#tier}

Tier 1 stations have at least 22 complete reference years, Tier 2 at least 12; both need a
complete current period. "Provisional" stations are missing 3–10 days of the current period
(usually late reports); their totals are lower limits.

## Precipitation measures

### Period total {#total_window}

Total precipitation from the start date to the end date, in mm. Days reported as one multi-day total
count in full. Valid if no more than 2 days are missing.

### Sub-period total {#total_focus}

Total precipitation over the highlighted sub-period, in mm. Same rules as the period total.

### Driest 30 days {#driest30_mm}

The lowest total over any 30 consecutive days between the start and end dates, in mm. Each
year finds its own driest 30-day stretch (so the dates differ from year to year; hover a bar on
the Stations tab to see them), and the years are then compared. It measures how dry the driest
month-long stretch of the period was, wherever it fell. A stretch counts if no more than 2 of its
days are missing.

### Driest 45 days {#driest45_mm}

As the driest 30 days, for 45 consecutive days.

### Wet days {#n_wet_scaled}

The number of days in the period with at least the wet-day threshold (1.0 mm by default; 0.2 mm
as a sensitivity option). Days hidden inside a multi-day total are estimated from the station's
usual chance of rain, and missing days are scaled, so stations with a few gaps stay comparable.

### Wet-day intensity {#sdii}

The average amount on a wet day: total precipitation on wet days divided by the number of wet days
in the period, in mm per wet day (often called SDII, the simple daily intensity index). It is an
average over every wet day, including the many light ones, not a daily maximum, so it is much
smaller than the wettest day. For the largest single day, see "Wettest day".

### Longest dry spell {#spell_max_win}

The longest run of consecutive dry days (below the wet-day threshold) inside the period, in days.
A spell that started before the period counts only its days inside it.

### Fraction of days dry {#frac_dry}

The share of days in the period below the wet-day threshold (0 to 1).

### Dry spells of 7 days or more {#n_spells_ge7}

How many separate dry spells of at least 7 days occurred in the period.

### Days to half the typical total {#half_days}

How many days after the period start it took for half of the station's typical (median) period
total to fall. Early means a wet start; late means a slow start. If half the typical amount had not
fallen by the end date, the value is missing (and the year counts as later than any other).

### Wettest day {#max_daily}

The largest single-day total in the period, in mm.

### Heavy-precipitation days {#n_heavy_p95}

Days in the period above the station's own 95th percentile of wet-day amounts (from the reference
years, same dates).

### Log anomalies: frequency and intensity {#a_N}

The period total is split into two parts: ln(P/P̄) = ln(N/N̄) + ln(I/Ī), where N is the number of
wet days and I the wet-day intensity, each against its reference median. A negative frequency term
means fewer wet days than typical; a negative intensity term means less rain per wet day. The two
add up (approximately) to the total anomaly.

### Intensity term {#a_I}

The ln(I/Ī) part of the split above: below zero, less rain per wet day than typical.

## Temperature

### Daily maximum, minimum and range {#tmax}

Period averages of the daily maximum (Tmax, the daytime high), daily minimum (Tmin, the overnight
low) and their difference (diurnal temperature range, DTR). Anomalies are against the
reference-period average for the same dates. A period counts with no more than 5 missing days per
30 and no more than 3 in a row.

### Joined records and temperature {#tjoin}

Some stations changed ID when instruments were replaced (most airports in 2012–13). For
precipitation the old and new records are joined; for temperature they are kept apart, because the
new instruments read 0.2–1.1 °C differently. The Stations tab then shows each ID's temperature
record as a separate line.

## Rivers and lakes

### Flow and level ranks {#water}

Average river flow (or lake level) over the period, ranked against the same dates in every year with
no more than 2 missing days since the stated year (1985 by default). Categories: lowest; 2nd or
3rd lowest; in the lowest quarter of years; middle half; higher than usual. Recent days are
provisional Water Survey of Canada data and can change.

### Regulation {#regulation}

Gauges below dams, weirs or diversions are marked as regulated (thick outline). Their flow reflects
operating decisions as well as weather. The list is in `config/regulation.csv`; unlisted gauges
are "not checked", and other gauges may also be influenced by a dam or weir.

## Charts, tab by tab

### Summary

- **Summary boxes**: the headline numbers. Each is a median across stations; the link at the bottom
  of each box shows which stations are included.
- **Map**: each station's focus-period precipitation as % of typical.
- **Rain since the season start**: accumulated precipitation for the chosen station, from the season
  start, with the period shaded (switch "Accumulate from" to start at the period instead). Red: this year.
  Dashed: the reference-period median. Dark grey band: the middle 80% of reference years. Light grey:
  the full range (driest to wettest year).

### Maps

Choose a variable, a measure, the wet-day threshold and a statistic. The bar chart on the right
ranks the same stations; the table below lists the numbers. Click a dot to open the station.

### Stations

- **Accumulated**: as on the Summary tab.
- **Year by year**: the chosen measure for every year; red is this year, the dashed line the
  reference-period median.
- **Daily precipitation in the period**: one bar per day; grey bars are multi-day totals reported on
  one day.
- **Temperature, year by year**: focus-period averages of Tmax (red) and Tmin (blue).
- **All measures**: this year's value, the typical value, % of typical and rank for every measure.

### Rivers & lakes

Map and ranked list of gauges. In the ranked list each grey bar spans the years available at that
gauge; the dot is this year's rank.

### Coherence

- **By region**: the spread of station values within each region.
- **How many stations ranked 1st, 2nd, …**: if this year were unremarkable, the bars would be roughly
  level; a pile-up at rank 1–3 means the dryness was widespread.
- **Frequency or intensity?**: the log split described above, one dot per station. Dotted lines join
  points with the same total anomaly.

### ENSO

- **Pre-registered test**: the one test fixed before looking at the results: Vancouver Island
  period precipitation against July–September Niño 3.4, expecting El Niño years to be drier. For any
  other period the index season follows the period and the test is labelled exploratory.
- **Scatter**: each dot is a year; the line and band are a least-squares fit and 90% prediction band
  from years before this one. This year (red) is not used in the fit.
- **Correlation by index and season**: the seasons follow the period: three leading seasons (the 3
  months before the start month, the 3 months ending in it, the 2 months ending in it, the start month)
  and one concurrent season (3 months around the middle of the period). Every combination tested; ✱ marks results that survive
  correction for testing many combinations (Benjamini–Hochberg, q ≤ 0.10).
- **Composites**: average score in El Niño, neutral and La Niña years.
- **Regressions**: ENSO alone; ENSO plus the part of PDO not explained by ENSO; PNA; ENSO plus PNA.
- **Station by station**: each station's correlation; thick outlines pass a field-significance test.
- **Analogue years**: past years with a similar ENSO state, and how their period turned out.
- **AHCCD check**: the same correlation from Environment Canada's homogenized monthly data, as a
  check that station changes are not driving the result.

Scores used in the ENSO tab are rank-based z-scores: 0 is typical, −1 is about the driest sixth of
years, +1 about the wettest sixth.
