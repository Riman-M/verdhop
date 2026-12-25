# Sources of the slot accuracy inputs

All files in this folder were prepared on 21 December 2026, before any run of the study.

## azure-rtt-p50-europe-2026-07.csv

- Content: P50 round-trip times in milliseconds between the 19 European Azure regions, one row per direction (source, destination, rtt_ms), 342 rows.
- Source: Microsoft Learn, "Azure network round-trip latency statistics", https://learn.microsoft.com/en-us/azure/networking/azure-network-latency, the four Europe tabs (Western Europe, Central Europe, Nordic Countries, UK / Northern Europe). The page dates its dataset July 30, 2026, covering the 30-day period ending on that day. Tables give the source region by row and the destination region by column.
- How it was taken: from the Markdown source of that page in the MicrosoftDocs/azure-docs repository (articles/networking/azure-network-latency.md, commit f7b00714dc559976c34e092517f43fa29f577669, 20 December 2026, ms.date 07/30/2026). Region names are written in lower case without spaces, as Azure names them.
- Check: studies/slot-accuracy/check_latency_table.py compares every value with the page (downloaded, saved from a browser, or the Markdown source) and writes results/slot-accuracy/latency-table-check.csv.

## azure-region-coordinates-europe.csv

- Content: latitude, longitude and physical location of the same 19 regions, as published.
- Source: Azure region metadata as returned by the Azure Resource Manager list-locations operation (Azure CLI: az account list-locations; documented at https://learn.microsoft.com/rest/api/resources/subscriptions/list-locations).
- How it was taken: the operation needs an Azure sign-in, so the values were read from the cached copy of its output in Microsoft's Terraform module Azure/terraform-azurerm-avm-utl-regions (modules/cached-data/locations.tf.json, commit 51a5ba6b178c8585e96ff334949be435b59fdc5e, 9 December 2026). The 13 regions that also appear in the public copy used by the offloading study (https://gist.github.com/lpellegr/8ed204b10c2589a1fb925a160191b974) have the same values there. Austria East, Belgium Central, Denmark East, Italy North, Poland Central and Spain Central are not in that copy.

## coordinate-corrections.csv

- Content: published coordinates that the scripts replace, each with the published value, the value used and the reason.
- Spain Central: published latitude 40.4259, longitude 3.4209 lies in the Mediterranean Sea, while the published physical location is Madrid. The scripts use longitude -3.4209. fit_latency.py also writes the fit with the published value, results/slot-accuracy/latency-fit-published.csv, for the record (see PLAN.md, Changes).
- The scripts stop if the published value in azure-region-coordinates-europe.csv differs from the one named here.

## edge-city-coordinates.csv

- Content: GeoNames id, name, country and coordinates of the five edge cities.
- Source: GeoNames gazetteer pages https://www.geonames.org/<id>, read on 21 December 2026: Berlin 2950159, Madrid 3117735, Amsterdam 2759794, Warsaw 756135, Stockholm 2673730.

## sites.csv

- Content: the ten sites of the study, their role, CarbonCast region and where each takes its coordinates (geonames or azure-region).

## pue.csv

- Edge sites: 1.56, the global average annual PUE in the Uptime Institute Global Data Center Survey 2024.
- West Europe: 1.158, Microsoft fact sheet "Netherlands (West Europe)", January to December 2022, https://datacenters.microsoft.com/globe/pdfs/sustainability/factsheets/Netherlands%20(West%20Europe).pdf
- Sweden Central: 1.172, Microsoft fact sheet "Sweden (Sweden Central)", January to December 2022, https://datacenters.microsoft.com/globe/pdfs/sustainability/factsheets/Sweden%20(Sweden%20Central).pdf
- Spain Central and Poland Central: the fact sheets (https://datacenters.microsoft.com/wp-content/uploads/2024/08/Spain%20(Spain%20Central).pdf and .../Poland%20(Poland%20Central).pdf) give only a design PUE of 1.12 and state that the region was not yet in operation. Germany West Central: no Germany fact sheet with a PUE was found. These three use 1.185, Microsoft's reported actual PUE for EMEA (Microsoft Azure blog, "How Microsoft measures datacenter water and energy use to improve Azure cloud sustainability", April 2022; the value is read from its chart and reported in the press at the time).

## CarbonCast lifecycle emissions (not in Git)

- Files: DE, ES, NL, PL and SE _lifecycle_emissions.csv from https://github.com/carbonfirst/CarbonCast, folder data/<REGION>/, at commit 12d6989beb30d2d1a48ea8ef8c0c83745d4dac9d (18 June 2024; Apache-2.0 licence). The study reads the carbon_intensity column for the twelve hours from 2021-07-05 00:00 UTC.
- Place them in data/carboncast/. cells.py stops unless each file has the Git blob id it holds for that commit (line endings are read as LF, so a copy saved with Windows line endings also passes).

## Azure Functions 2019 trace (not in Git)

- Source: https://github.com/Azure/AzurePublicDataset/releases/download/dataset-functions-2019/azurefunctions_dataset2019_azurefunctions-dataset2019.tar.xz, extracted to data/raw/azure-functions-2019/.
- Day 1 is prepared with: verdhop prepare-azure --trace-dir data/raw/azure-functions-2019 --days 1 --out-dir data/azure-functions-2019. The preparation keeps 45,217 functions and 895,693,876 invocations of day 1 and drops a share of 0.0155 of the invocations for lack of a duration record (data/azure-functions-2019/prepare-summary.csv).
