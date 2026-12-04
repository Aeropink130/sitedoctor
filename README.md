# Aeropink SiteDoctor — 0.5.0-beta

Local technical website audit. Built out of curiosity. Python 3.10+, standard library only.

## Quick start / Inicio rápido

For the Windows x64 binary, use Windows 10/11 and install the current Microsoft Visual C++ Redistributable x64 directly from Microsoft if needed: https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist (https://aka.ms/vc14/vc_redist.x64.exe). The ZIP intentionally excludes separate Microsoft runtime DLLs. Python is not required for the executable. It is unsigned. Extract the entire ZIP into a new folder. On Windows double-click `Start-SiteDoctor.cmd` or open PowerShell in that folder. Commands below use Python installed locally (or `py -3` on Windows).

```powershell
python sitedoctor.py efid.edu.mx --pages 30 --images 20 --lang es --report efid-v05-basic.html --json-report efid-v05-basic.json
python sitedoctor.py aeropink.dev --pages 20 --report aeropink.html
python sitedoctor.py aeropink.dev --pages 20 --report audit.csv
python -m unittest -v
```

`--pages 1-30` limits primary page requests, including the initial URL; redirects, DNS, TLS, HEAD, robots, sitemap documents and optional asset probes are extra. Default: one page. `--links N` raises budget to at least `N+1`. `--images 0-30` is opt-in (default 0); it probes eligible same-origin static image URLs, honoring robots. `--timeout 1-15` is per socket operation (default 5 seconds). Reports never overwrite existing files. `--lang en|es` controls HTML presentation (default en); raw technical evidence and JSON/CSV identifiers remain in their original language. HTML contains expandable groups; expand desired sections before printing/PDF. JSON preserves individual records; CSV exports findings, not full audit metadata. HTML and JSON can be saved in a single run using `--json-report`.

## 0.5 updates / Novedades 0.5

```powershell
python sitedoctor.py efid.edu.mx --pages 30 --images 20 --resources 20 --lang es --report efid-v05.html --json-report efid-v05.json
```

The executive summary ranks up to five warning/error groups; HTML filters by category and severity use CSS `:has()` (modern browser required; all findings remain available otherwise). `--resources 0-30` adds opt-in size probes of same-origin query-free linked CSS, JS and font files, honoring robots. Size limits are diagnostic heuristics (CSS/fonts 150 KB, JS 300 KB); no CSS imports, srcset or CSS font discovery. Unknown lengths use the bounded fallback below; unexpected MIME types are not scored. Images use the existing separate `--images` budget. Possible soft 404 warnings use observed HTTP 200 error-like page titles, not Google's classification. Structured data fields are limited informational hints for selected types, not semantic validation. Score model is now `weighted-rules-v3`; numeric deltas against earlier alpha score models are disabled.

### Resource measurement / Medición de recursos

For each selected asset: request HEAD with `Accept-Encoding: identity`. If unavailable, use one GET with `Range: bytes=0-0`; a valid 206 Content-Range provides the declared total, while a 200 response provides a declared length or a bounded body read. No redirects are followed for asset probes. The fallback reads at most the warning threshold plus one byte per asset (maximum 500,001), sharing 8 MiB of application body reads across both asset modules. This is not a wire traffic cap: HTTP buffering, headers, other crawler requests and browser traffic are excluded. Read errors, unsupported encoding or malformed response metadata can leave size unknown. A partial sample above threshold can warn; a partial sample below threshold cannot pass. A declared size is not independently verified. `asset_measurements` in JSON records method, threshold, measured or declared bytes, exact-vs-lower-bound and whether a complete body was read. The HTML includes provenance in each finding. `--images` and `--resources` each select up to 30 candidates, at most two HTTP requests per candidate. Candidates remain same-origin, query-free, robots-permitted; optional GETs may download content but do not execute it.

Module cards and JSON distinguish not requested, not reached, blocked, no eligible resources, unavailable, partial, completed within scope, and failure. Completed means selected checks evaluated, not whole-site coverage or exact measurements. Ineligible candidates and unexamined budget are visible in counts. Lighthouse import and comparison failures preserve the static report. Lighthouse opportunities (up to 20) are extracted only from supported performance audit fields; savings are estimates, not additive. Network requests (up to 25 largest transfer entries displayed) show separate reported transfer and resource bytes, with counts of known sizes. They are browser lab data, not unique asset totals or part of SiteDoctor's score. No listed URLs are fetched by the importer. Missing audit fields are reported as unavailable, not zero. Raw technical evidence, including Lighthouse audit titles, may remain in English.

### Run Lighthouse locally / Ejecutar Lighthouse localmente

Optional: install Chrome and a compatible Node.js version (current Lighthouse documentation specifies Node 22 LTS or later), then install Lighthouse yourself:

```powershell
npm install -g lighthouse
python sitedoctor.py efid.edu.mx --pages 30 --images 20 --resources 20 --lang es --lighthouse --device mobile --report efid-lab.html --json-report efid-lab.json
```

Use `--device desktop` for the desktop preset. `--lighthouse-timeout 30-300` defaults to 120 seconds. If auto-discovery cannot locate the CLI, specify its trusted local JavaScript entry with `--lighthouse-cli "C:\path\to\node_modules\lighthouse\cli\index.js"`. For Chrome discovery, set `CHROME_PATH` if necessary. No shell, automatic installation, npx or paid API; Node executes the locally installed CLI. The browser runs page scripts and may contact other origins, outside the static crawl's robots/URL scope. The lab run measures just the final page; do not use on untrusted pages or with sensitive browser profiles. SiteDoctor does not disable certificate validation or Chrome sandbox. CLI failure or timeout preserves the static report and records the error; on Windows a timeout may leave Chrome children requiring manual cleanup. The 0.5 alpha was exercised with real Lighthouse on Windows on three authorized sites; the initial beta executable passed Windows smoke tests and a local user test. The distribution excluding Microsoft runtime DLLs is checked separately in CI. Use `--lighthouse-json` instead for a previously generated lab report. Official installation and CLI reference: https://github.com/GoogleChrome/lighthouse#using-the-node-cli

## Existing checks / Comprobaciones existentes

- Weighted scoring by rule and category, separate coverage, repeat observations grouped; contextual checks for HSTS, CSP presence, nosniff, framing, referrer and permissions policies. These are configuration hints, not vulnerability tests.
- Sitemap discovery from robots.txt and common path; at most 4 same-origin sitemap documents and 1000 total loc entries (including child references). XML DTD/entities rejected. Same-origin eligible URL checks share the page budget. Link discovery takes priority over sitemap-only URLs. Status, redirect, noindex and canonical mismatches are reported. Potential orphan candidates are relative to the starting page and static graph, not confirmed orphans. If graph incomplete, candidates are informational.
- JSON-LD syntax and observed types (no schema semantics/rich-result eligibility). Missing JSON-LD is informational.
- Optional static image size samples; >500,000 bytes is a warning, not a universal optimization rule. No srcset/CSS/browser evaluation in this check. Performance category is limited to evaluated static image and CSS/JS/font sizes, or N/A when none evaluated. Timings and compression remain informational.
- Spanish/English HTML layout and recommendations, grouped expandable findings, CSV export with formula mitigation.
- Local historical comparison and optional Lighthouse JSON import.

## Scoring / Puntuación

Each scored rule averages its pass (1), warning (0.5) and error (0) outcomes before weighting. Rule weights default to 1; higher weights for HTTP status and TLS (4), DNS, HTTPS redirection, index directives, sitemap URL, broken links, mixed content and HTML coverage (3), canonical, sitemap, HSTS, CSP and framing (2). Category weights: Availability 15, SEO 20, Indexability 20, Performance 10, Accessibility 10, Security 15, Social 2, Links 8. Categories with no evaluated rules are excluded and weights renormalized. Informative and skipped checks do not count. Coverage shows the number of pages and sitemap URLs examined and the scored category weight. It is not percent of the whole website. Scores are heuristic, version-specific, not Google rankings, Lighthouse, WCAG conformance or security certification. High scores can coexist with critical findings: inspect the issue list, not only the number. Do not compare score numbers directly across score model versions.

## History / Historial

```powershell
python sitedoctor.py efid.edu.mx --pages 30 --images 20 --lang es --compare efid-v03.json --report efid-next.html --json-report efid-next.json
```

Previous JSON must use the same normalized target. Findings are compared by category, rule and URL. New, repeated, now passing, and not reobserved are distinct; not reobserved does not mean fixed. Numeric delta appears only with matching score model, coverage counts and evaluated keys. Even then network and content can vary. No automatic history database.

## Optional Lighthouse / Lighthouse opcional

Export an existing Lighthouse JSON report from a browser or separately installed CLI. Then:

```powershell
python sitedoctor.py https://efid.edu.mx/ --pages 30 --lang es --lighthouse-json lighthouse.json --report efid-lab.html
```

The imported final/requested URL must exactly match the audit target or final URL. Imports lab performance score, LCP, CLS, TBT, FCP and Speed Index where available. Import mode does not install or execute Lighthouse, launch a browser, request PageSpeed data or infer INP. The separate --lighthouse mode runs a locally installed CLI. Lab data is not real-user Core Web Vitals and does not affect the SiteDoctor score. Imported JSON is limited to 8 MiB. No mandatory dependencies or paid API.

## Scope / Limitaciones

Use only on authorized public sites with safe GET endpoints. Initial request and HTTP-to-HTTPS probe may follow up to five redirects, including other origins. Optional crawl and redirects stay in the final origin, excluding query strings, common sensitive endpoint names and typical static assets. Sitemap documents also use a bounded same-origin scope. These exclusions are not a guarantee against state-changing GET. Robots handling uses Python robotparser (limited wildcard/group semantics). If unavailable or invalid, optional page and image crawling is disabled; initial URL and auxiliary metadata probes are not gated by robots. HTML sample capped at 512 KiB; truncated/compressed samples skipped. The static crawler has no JavaScript rendering, authentication, form submission, external-link crawl, vulnerability exploitation, search rankings, actual index status, or full accessibility audit. DNS/timeouts/slow transfer may exceed nominal timeouts; no whole-run deadline. Requests may use system proxies; TLS certificate probe connects directly. HTML escapes untrusted content, includes CSP and no remote assets. Reports may contain sensitive paths, URLs, IPs and headers; review before sharing. No telemetry.

## Status

Public beta source. Windows, Linux and macOS CI plus frozen-executable smoke tests are required for the binary release. MIT license covers the project source; third-party notices accompany the executable. See BUILD.md and SECURITY.md. The Windows package depends on the official installed Microsoft runtime and is not a fully self-contained installer. Check GitHub Releases for available assets; source usage remains independent of the binary release.

[Aeropink](https://aeropink.dev) · [Support (optional)](https://buymeacoffee.com/aeropink)
