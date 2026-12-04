# Dependencies and licenses

Rule for this repository: only maintained, permissively licensed libraries, and every one is listed here before it is installed.

How this list was made (2026-12-02): `pip install --dry-run` resolved the full set without installing it, then each package's declared license was read from the public package index for the exact version resolved. After installation the license file shipped inside each package was read and matched against the standard wording of each license; the last column records which wording was found. mypy's file carries MIT plus Apache-2.0 and PSF-2.0 notices for bundled type stubs; `packaging` is dual licensed. All are permissive.

## Shipped with the core (runtime)

| Package | Version | Declared license | Why it is here | License file checked |
|---|---|---|---|---|
| annotated-types | 0.8.0 | MIT | Required by pydantic | text of LICENSE: MIT |
| pydantic | 2.14.4 | MIT | Scenario and model input schemas | text of LICENSE: MIT |
| pydantic_core | 2.50.5 | MIT | Required by pydantic | text of LICENSE: MIT |
| PyYAML | 6.0.4 | MIT | Reads scenario files | text of LICENSE: MIT |
| typing-inspection | 0.4.5 | MIT | Required by pydantic | text of LICENSE: MIT |
| typing_extensions | 4.16.0 | PSF-2.0 | Required by pydantic | text of LICENSE: PSF-2.0 |

## Development only (never shipped, never imported by the core)

| Package | Version | Declared license | Why it is here | License file checked |
|---|---|---|---|---|
| iniconfig | 2.3.1 | MIT | Required by pytest | text of LICENSE: MIT |
| mypy | 1.15.0 | MIT | Strict type check | text of LICENSE: Apache-2.0, MIT, PSF-2.0 |
| mypy_extensions | 1.2.0 | MIT | Required by mypy | text of LICENSE: MIT |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | Required by pytest | text of LICENSE, LICENSE.APACHE, LICENSE.BSD: Apache-2.0, BSD |
| pluggy | 1.7.0 | MIT | Required by pytest | text of LICENSE: MIT |
| Pygments | 2.21.0 | BSD-2-Clause | Required by pytest | text of LICENSE: BSD |
| pytest | 9.2.0 | MIT | Runs the tests | text of LICENSE: MIT |
| ruff | 0.17.6 | MIT | Lint and format check | text of LICENSE: MIT |
| pip | 24.2 | MIT | The installer that comes with the virtual environment; a tool, not imported by this code. It carries its own copies of other libraries, one of them `certifi` (MPL-2.0) | text of LICENSE.txt: MIT |
| setuptools | 84.2.1 | MIT | Builds the editable install | not installed here: used only inside the isolated build step |
| types-PyYAML | 6.0.12.20261122 | Apache-2.0 | Type stubs for PyYAML | text of LICENSE: Apache-2.0, MIT |

## Orbital package (runtime, added 2026-12-02 for Phase 2)

Listed here before installation. Declared licenses read from the package index for the exact versions resolved; the last column records what the shipped license files say (read after installation).

| Package | Version | Declared license | Why it is here | License file checked |
|---|---|---|---|---|
| sgp4 | 2.27 | MIT | SGP4 orbit propagation from two-line elements (port of the reference code) | text of LICENSE: MIT |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Arrays for coverage over many satellites, times and grid points | text of LICENSE.txt: BSD-3-Clause, plus the bundled-component notices below |

## Decisions

- **mypy is pinned below 1.16.** From 1.16 on, mypy depends on `pathspec`, which is under the Mozilla Public License 2.0 (weak copyleft, not permissive). mypy 1.15.0 does not need it. This is a development tool only; if a newer mypy is wanted later, accepting `pathspec` as a dev-only exception is a decision for the owner.
- **No plotting or templating library.** Report charts are inline SVG written by the core, and the HTML is built with the standard library, so the report adds no dependency.
- **No numeric library in the core.** Percentiles and the random streams use the standard library only. The orbital package will add its own numeric dependencies and list them here first.
- **numpy's license file names one non-permissive component, and this install does not contain it.** The file lists the GCC runtime library `libgfortran` (GPL-3.0-or-later with the GCC runtime library exception, which permits use by non-GPL programs) for wheels that bundle OpenBLAS. The macOS arm64 wheel installed here contains no `.dylib`, no libgfortran and no OpenBLAS file (checked by listing the package). Linux wheels, including the one a Docker build would pull, do bundle it. This repository does not redistribute numpy. Accepted 2026-12-02 (the owner said to settle the open items; this one was settled as accept): the runtime exception exists so that programs like this one can use the library, numpy is the standard array library, and nothing of it is copied into this repository. If this project ever ships a container image or a bundled installer, that image redistributes the Linux wheel and its license files must go with it.
- **No skyfield.** The plan named it as a candidate for frames and passes. It pulls in `certifi`, which is MPL-2.0, the same problem as `pathspec`. The orbital package does the one frame conversion it needs itself (TEME to Earth-fixed by sidereal angle) and says what that leaves out.
- **Phase 3 added no dependency.** The risk cases, the close-approach screen and the comparison page use numpy, sgp4 (its `exporter` module writes the synthetic debris sample) and the standard library.
- **This repository's own license is MIT** (`LICENSE`), the default named in the build prompt, chosen 2026-12-02.
- **The standard library** (Python 3.12, PSF-2.0) supplies `random`, `heapq`, `hashlib`, `json`, `csv`, `argparse`.

## Container tools (installed on the build machine 2026-12-02, with TJ's approval; not part of the project)

| Tool | Version | License | Why |
|---|---|---|---|
| Colima | 0.10.3 | MIT | Runs the Linux VM that containers run in on macOS |
| Docker CLI | from Homebrew | Apache-2.0 | Makes and runs the image |
| Lima | pulled in by Colima | Apache-2.0 | The VM manager under Colima |

The image itself starts from `python:3.12-slim` (Debian, many licenses, including GPL components of the base system). Nothing in this repository redistributes that image; anyone who publishes one takes on its license notices, including the numpy note above.

## Local API and web interface (added 2026-12-02, after TJ chose to build them)

Listed before installation. Declared licenses are from the package indexes for the versions resolved; the last column is filled in from the shipped license files after installation.

### API (Python, `api/`)

| Package | Version | Declared license | Why it is here | License file checked |
|---|---|---|---|---|
| fastapi | 0.165.0 | MIT | The local HTTP API between the interface and the stored runs | text of LICENSE: MIT |
| starlette | 1.10.0 | BSD-3-Clause | Required by fastapi | text of LICENSE.md: BSD-3-Clause |
| uvicorn | 0.55.0 | BSD-3-Clause | Serves the API on 127.0.0.1 | text of LICENSE.md: BSD-3-Clause |
| anyio | 4.16.0 | MIT | Required by starlette | text of LICENSE: MIT |
| h11 | 0.16.0 | MIT | Required by uvicorn | text of LICENSE.txt: MIT |
| click | 8.5.1 | BSD-3-Clause | Required by uvicorn | text of LICENSE.txt: BSD-3-Clause |
| idna | 3.20 | BSD-3-Clause | Required by anyio | text of LICENSE.md: BSD-3-Clause |
| annotated-doc | 0.0.7 | MIT | Required by fastapi | text of LICENSE: MIT |
| opentelemetry-api | 1.45.3 | Apache-2.0 | Pulled in by this fastapi/starlette release; nothing here sends telemetry and no exporter is installed | text of LICENSE: Apache-2.0 |

No `httpx`: it needs `certifi` (MPL-2.0). The API tests start the real server and call it with the standard library.

### Web interface (JavaScript, `apps/orbital-ui/`), direct dependencies

| Package | Version | Declared license | Why it is here |
|---|---|---|---|
| react, react-dom | 19.3.1 | MIT | The interface |
| vite | 7.3.8 | MIT | Development server and bundler (development only); see the note on version 8 below |
| typescript | 7.0.2 | Apache-2.0 | Type checking (development only) |
| d3-geo | 3.1.2 | ISC | Map and globe projections |
| topojson-client | 3.1.0 | ISC | Reads the coastline file |
| world-atlas | 2.0.2 | ISC | Coastlines at 1:110m, made from Natural Earth, which is public domain |
| @types/react, @types/react-dom, @types/d3-geo, @types/topojson-client, @types/geojson | current | MIT | Type declarations (development only) |
| three | 0.187.0 | MIT | The three-dimensional scene of the night pass view (added 2026-12-03). Its orbit controls and bloom passes are the ones shipped inside the package, bundled by Vite; nothing is loaded from a CDN |
| @fontsource/barlow, @fontsource/barlow-condensed | 5.3.0 | OFL-1.1 | The Barlow and Barlow Condensed fonts as files bundled with the page (added 2026-12-03). Only the Latin subset at weights 400 and 500 is imported |
| @types/three | 0.187.0 | MIT | Type declarations (development only). It pulls in @dimforge/rapier3d-compat 0.12.0 (Apache-2.0), @tweenjs/tween.js 23.1.3, @types/stats.js 0.17.4, @types/webxr 0.5.24, fflate 0.8.3 and meshoptimizer 1.1.1 (all MIT), none of which reaches the bundle |

Vite is used without its React plugin (esbuild compiles the JSX), which keeps Babel and its data packages out. Everything these pull in is scanned after installation by `apps/orbital-ui/scripts/licenses.mjs`; its summary is recorded below.

Scan after installation (2026-12-02, `npm run licenses`): 31 packages installed; MIT 22, ISC 6, Apache-2.0 2, BSD-3-Clause 1; every declared license is on the permissive list. **Vite is pinned to 7.3.8 on purpose.** Vite 8.4.1 was tried first and pulls in `lightningcss`, which is MPL-2.0, the same kind of license that ruled out skyfield and newer mypy; the scan caught it, and Vite 7 does not need it. The scan reads declared licenses only; the license files of the 31 packages were not read one by one.

### Night pass view (added 2026-12-03)

Scan after installation (2026-12-03, `npm run licenses`): 42 packages installed; MIT 30, ISC 6, Apache-2.0 3, OFL-1.1 2, BSD-3-Clause 1; every declared license is on the permissive list. `OFL-1.1` was added to the list in `apps/orbital-ui/scripts/licenses.mjs` for the two font packages and nothing else; before it was added the scan failed on exactly those two. The `LICENSE` file shipped in each font package was read: "Copyright 2017 The Barlow Project Authors (https://github.com/jpt/barlow)" and "This Font Software is licensed under the SIL Open Font License, Version 1.1." The OFL allows bundling and redistribution with software; the fonts are not sold by themselves and are not renamed or modified. The `LICENSE` file shipped in `three` was read: "The MIT License, Copyright 2010-2026 three.js authors". The license files of the other packages were not read one by one.

**Earth pictures (NASA), bundled in `apps/orbital-ui/src/assets/`.** Both were fetched on 2026-12-03 and scaled to 2048 by 1024 pixels with the macOS `sips` tool. Together they are 524 kB. They are NASA works and are not covered by this repository's MIT licence (`LICENSE`), which covers the code; the terms that apply to them are NASA's, quoted below.

SHA-256 of the two scaled files as they ship (taken 2026-12-03 with `shasum -a 256`): `earth-day.jpg` `a87ad12ba15c824ef6e7d0b1907717897acd7363eadb70903ed78a1854a59acd`, `earth-night.jpg` `88171111855d2426dbab45aa5576e9f8be3c54ef98745150d7b5f6e0f837ec4b`.

| File | Made from | Source page | Bytes |
|---|---|---|---|
| `earth-day.jpg` | Blue Marble: Next Generation, base map, March 2004: `https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/bmng-base/march/world.200403.3x5400x2700.jpg` (SHA-256 of the download `0d9967be048b5e2ba62195dd610042c9e0926b4eb9d1e9ae53dbf20eaadd9228`) | "Blue Marble: Next Generation, Base Map", NASA Science: `https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-map/` | 361,669 |
| `earth-night.jpg` | Black Marble 2016, grayscale, 0.1 degree: `https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/144000/144897/BlackMarble_2016_01deg_gray.jpg` (SHA-256 of the download `4d2158f59123dadf0696a1cf8909c45018a1de8d0daab40da04122a5aa7f27c6`) | "Earth at Night/Black Marble: Flat Maps", NASA Science: `https://science.nasa.gov/earth/earth-observatory/earth-at-night/maps/` | 162,444 |

Usage terms, read on 2026-12-03 at `https://www.nasa.gov/nasa-brand-center/images-and-media/` ("NASA Images and Media Usage Guidelines"), quoted: "NASA content – images, audio, video, and media files used in the rendition of 3-dimensional models, such as texture maps and polygon data in any format – generally are not subject to copyright in the United States. You may use this material for educational or informational purposes, including photo collections, textbooks, public exhibits, computer graphical simulations and Internet Web pages." and "NASA content used in a factual manner that does not imply endorsement may be used without needing explicit permission. NASA should be acknowledged as the source of the material." The same page says third-party material on NASA sites is "marked identified as copyright protected with the name of the copyright holder"; neither source page carries such a mark. The page credits NASA in its footer and uses no NASA logo. Both quotations are verbatim, including the two en dashes in the first; they were compared with the page character by character on 2026-12-03 and are left as NASA wrote them. What was not confirmed: the older Visible Earth pages for these images (`visibleearth.nasa.gov/images/57752`, `/144898`) now redirect to the NASA Science Earth Observatory front page, so the per-image credit lines they carried were not read this session, and the guidelines page has a separate section on commercial use that was not assessed, because this project is not sold.
