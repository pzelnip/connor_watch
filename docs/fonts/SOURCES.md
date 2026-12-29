# Font sources

Written by `scripts/fetch_fonts.sh --refresh`; don't edit by hand.
`scripts/fetch_fonts.sh` downloads the files below again, trims them and
checks each SHA-256.

Each file is the `/* latin */` face from this Google Fonts stylesheet:

https://fonts.googleapis.com/css2?family=Bebas+Neue&family=Barlow:wght@400;600;700&family=Barlow+Condensed:wght@600;700&display=swap

It's then trimmed with fonttools 4.69.1 to the characters in its
unicode-range below.

## Fonts

### barlow-400.woff2

- URL: https://fonts.gstatic.com/s/barlow/v13/7cHpv4kjgoGqM7E_DMs5ynghnQ.woff2
- Original SHA-256: `7a686e76312866b7d506c103e51a829d4c96a0b4576835128d3b7b53801c095a`
- SHA-256: `dc8b6d1f2fbcb798cd2afb2751f367e6f46f5ec9e096aa072fce739a9771b4c2`
- unicode-range: `U+0020-007E, U+00A0, U+00B7, U+00C0-00FF, U+0131, U+2013-2014, U+2018-2019, U+201C-201D, U+2026, U+202F, U+2039-203A, U+2191, U+2193, U+2212`
- Downloaded: 2026-12-28

### barlow-600.woff2

- URL: https://fonts.gstatic.com/s/barlow/v13/7cHqv4kjgoGqM7E30-8s51ostz0rdg.woff2
- Original SHA-256: `488b58098126c00b8fa77f4d58b0a4bc982e81e4c83323c1a73d9f1a67c15971`
- SHA-256: `ebdb24f3aa0b97975174b4e82f6cf83b5632522bab0197f589378308db13d2f9`
- unicode-range: `U+0020-007E, U+00A0, U+00B7, U+00C0-00FF, U+0131, U+2013-2014, U+2018-2019, U+201C-201D, U+2026, U+202F, U+2039-203A, U+2191, U+2193, U+2212`
- Downloaded: 2026-12-28

### barlow-700.woff2

- URL: https://fonts.gstatic.com/s/barlow/v13/7cHqv4kjgoGqM7E3t-4s51ostz0rdg.woff2
- Original SHA-256: `98aa8b5c2582107d73a6f1254f08b152b0c037ae5626a902dd44af8c781e0e6d`
- SHA-256: `6e811d1cf6e2dccd8075b89b992ee40f342b81e26bf345dcb4b976948b0f9f98`
- unicode-range: `U+0020-007E, U+00A0, U+00B7, U+00C0-00FF, U+0131, U+2013-2014, U+2018-2019, U+201C-201D, U+2026, U+202F, U+2039-203A, U+2191, U+2193, U+2212`
- Downloaded: 2026-12-28

### barlow-condensed-600.woff2

- URL: https://fonts.gstatic.com/s/barlowcondensed/v13/HTxwL3I-JCGChYJ8VI-L6OO_au7B4873z3bWuYMBYro.woff2
- Original SHA-256: `5bc49d41f32810a114765314392332ce2acae2276635eee265a50319a12c1b49`
- SHA-256: `c44a9b046d84a8d738197d974159cd6f146bc76d3f274836cfd028c31f31ab00`
- unicode-range: `U+0020-007E, U+00A0, U+00B7, U+00C0-00FF, U+0131, U+2013-2014, U+2018-2019, U+201C-201D, U+2026, U+202F, U+2039-203A, U+2191, U+2193, U+2212`
- Downloaded: 2026-12-28

### barlow-condensed-700.woff2

- URL: https://fonts.gstatic.com/s/barlowcondensed/v13/HTxwL3I-JCGChYJ8VI-L6OO_au7B46r2z3bWuYMBYro.woff2
- Original SHA-256: `e3e520cb7468f2efd60bc2ce96694567c3312f4ef414fffbe605e3ad146b24e6`
- SHA-256: `01ba3a4cde7f28e8c65f757019fc4b0a9b90f6ed84d3f55876805c10a6d3c5a3`
- unicode-range: `U+0020-007E, U+00A0, U+00B7, U+00C0-00FF, U+0131, U+2013-2014, U+2018-2019, U+201C-201D, U+2026, U+202F, U+2039-203A, U+2191, U+2193, U+2212`
- Downloaded: 2026-12-28

### bebas-neue-400.woff2

- URL: https://fonts.gstatic.com/s/bebasneue/v16/JTUSjIg69CK48gW7PXoo9WlhyyTh89Y.woff2
- Original SHA-256: `441b026df205d28954f61b6989c7bbd228c0adff42f746a266c6a5d89134bc34`
- SHA-256: `4db7d9a28d3321c3f8cd2a588af72979d3c73bbd4c8f54040050ce99e48a2f31`
- unicode-range: `U+0020-007E, U+00A0, U+00B7, U+00C0-00FF, U+0131, U+2013-2014, U+2018-2019, U+201C-201D, U+2026, U+202F, U+2039-203A, U+2191, U+2193, U+2212`
- Downloaded: 2026-12-28

## Licenses

All three families are under the SIL Open Font License, Version 1.1.
Each license file is the family's `OFL.txt` from the google/fonts
repository, downloaded 2026-12-28.

### Bebas Neue

- License: [bebas-neue-OFL.txt](bebas-neue-OFL.txt), from https://raw.githubusercontent.com/google/fonts/main/ofl/bebasneue/OFL.txt
- Copyright: Copyright © 2010 by Dharma Type.

### Barlow

- License: [barlow-OFL.txt](barlow-OFL.txt), from https://raw.githubusercontent.com/google/fonts/main/ofl/barlow/OFL.txt
- Copyright: Copyright 2017 The Barlow Project Authors (https://github.com/jpt/barlow)

### Barlow Condensed

- License: [barlow-condensed-OFL.txt](barlow-condensed-OFL.txt), from https://raw.githubusercontent.com/google/fonts/main/ofl/barlowcondensed/OFL.txt
- Copyright: Copyright 2017 The Barlow Project Authors (https://github.com/jpt/barlow)
