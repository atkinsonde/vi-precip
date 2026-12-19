# Where things are in the code

A map for making changes. Paths are relative to the project folder.

## I want to change…

| What | Where |
|---|---|
| Dates: period, highlighted sub-period, season start, reference years | `config/config.yaml` → `analysis` (`start_date`, `end_date`, `focus_start`, `focus_end`, `season_start`, `baseline`); one-run switches `--start-date` etc. (`cli.apply_dates`) |
| Wet-day thresholds, completeness rules, flag handling | `config/config.yaml` → `thresholds`, `completeness`, `qc` |
| Which stations are joined across an ID change | `config/composites.csv` (precipitation); `temperature.composites` in `config.yaml` |
| A station's region, or drop a station | `config/region_overrides.csv` |
| Region boundaries | `src/vi_precip/domain.py` (polygons and the West/East VI spine line) |
| The whole spatial domain | `--domain` on the command line, or `domain.spec` in `config.yaml`; presets in `src/vi_precip/spatial.py` |
| River gauges: regulated or natural | `config/regulation.csv`; `hydro.reviewed_natural` and `hydro.exclude` in `config.yaml` |
| ENSO test settings (index, season, permutations) | `config/config.yaml` → `enso` |
| Site title, byline, email, area descriptions | `config/config.yaml` → `site` |
| What a measure means / the text next to it on the site | `docs/GUIDE.md` (first paragraph under each `{#key}` heading) |
| How a precipitation measure is computed | `src/vi_precip/metrics.py` (`year_metrics`, `driest_periods`) |
| Ranks, % of typical, SPI, return periods | `src/vi_precip/anomalies.py` |
| Temperature periods and anomalies | `src/vi_precip/temperature.py` |
| River/lake downloads, ranks, the print map | `src/vi_precip/hydro.py`, `src/vi_precip/plots/water_map.py` |
| ENSO statistics | `src/vi_precip/enso_stats.py` (`Analysis.primary`, `.grid`, `.regressions`, …) |
| Climate index downloads | `src/vi_precip/indices.py` (`DEFAULT_SOURCES`) |
| What data the dashboard receives | `src/vi_precip/site.py` (`SiteBuilder.precip`, `.temperature`, `.water`, `.enso`, `.stations`, `.headline`) |
| Wording, charts and layout on the dashboard | `src/vi_precip/site_assets/app.js` (sections marked `-- NAME`, listed at the top of the file) |
| Page structure, tab contents, Methods text | `src/vi_precip/site_assets/index.html` |
| Colours, fonts, spacing, dark mode | `src/vi_precip/site_assets/style.css` (colour tokens at the top) |
| The briefing page | `src/vi_precip/brief.py`, figures in `src/vi_precip/plots/brief.py` |

## How the pieces run

`python run.py all` runs, in order: inventory (downloads, QC) → metrics → temperature → indices →
long record → hydro → enso → site. Each stage reads the previous stages' files in `data/` and
`outputs/tables/`, so a single stage can be rerun on its own (`python run.py site` rebuilds only the
dashboard). The command-line options are in `src/vi_precip/cli.py`.

## Naming conventions

- `window` = the period (start date to end date): `total_window`, `tmax_window`, `flow_window`.
- `focus` = the highlighted sub-period (the whole period if none is set): `total_focus`, `tmax_focus`, `flow_focus`.
- Years are season years, labelled by the end date's year; `Config.season_label(y)` gives "2025–26" for
  periods that cross January 1. All period bounds come from `Config.periods` (`config.Period.bounds`).
- Labels shown to readers come from `Config.window_label`, `focus_label`, `period_label_years`, `season_start_label`.
- Station IDs: ECCC climate IDs (`1018610`); joined records start with `C_` (`C_1018620`); long-record
  units start with `L_`; Water Survey gauges look like `08HA001`.
