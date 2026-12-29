#!/bin/sh
# Download the self-hosted fonts and trim them to the characters in CHARS,
# into docs/fonts/. Works from any directory. Needs uv, which fetches the
# pinned fonttools that does the trimming.
#
#   ./scripts/fetch_fonts.sh            Download the six files listed in
#                                       docs/fonts/SOURCES.md, trim them, and
#                                       check each SHA-256 before and after
#                                       against it. On any failure nothing in
#                                       docs/fonts/ changes.
#   ./scripts/fetch_fonts.sh --refresh  Ask Google Fonts for its current
#                                       files, download them and the OFL.txt
#                                       licenses, and rewrite SOURCES.md.
#                                       Review the result with `git diff`.
#                                       Run this after changing CHARS too, and
#                                       copy CHARS to each unicode-range in
#                                       docs/index.html.
#
# Everything is downloaded into a fresh temporary directory first and only
# copied into docs/fonts/ once every file has passed its checks.
set -eu
cd "$(dirname "$0")/.."

FONTS=docs/fonts
SOURCES=$FONTS/SOURCES.md
FACES="bebas-neue-400 barlow-400 barlow-600 barlow-700 barlow-condensed-600 barlow-condensed-700"
CSS_URL='https://fonts.googleapis.com/css2?family=Bebas+Neue&family=Barlow:wght@400;600;700&family=Barlow+Condensed:wght@600;700&display=swap'
# Google picks the font format from the User-Agent; a current browser's gets
# woff2.
UA='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36'
OFL_BASE='https://raw.githubusercontent.com/google/fonts/main/ofl'

# The characters to keep. Anything else renders in a fallback font. ASCII, the
# punctuation and arrows the page uses, and accented Latin letters: some are in
# names (Montréal), and dates are in the visitor's own language ("déc.").
CHARS='U+0020-007E, U+00A0, U+00B7, U+00C0-00FF, U+0131, U+2013-2014, U+2018-2019, U+201C-201D, U+2026, U+202F, U+2039-203A, U+2191, U+2193, U+2212'
# Pinned because another version could write different bytes, and so fail the
# checksums.
FONTTOOLS_VERSION=4.69.1
BROTLI_VERSION=1.2.1

die() { echo "fetch_fonts: $*" >&2; exit 1; }

sha256() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d' ' -f1
    else
        shasum -a 256 "$1" | cut -d' ' -f1
    fi
}

fetch() { # url dest
    curl -fsSL --proto '=https' --max-time 60 -A "$UA" -o "$2" "$1" || die "download failed: $1"
}

check_woff2() { # file
    [ "$(head -c 4 "$1")" = "wOF2" ] || die "$(basename "$1") is not a woff2 file"
}

# Keep only CHARS, and every layout feature (the page uses tabular figures).
trim_font() { # file dest
    uvx --quiet --from "fonttools==$FONTTOOLS_VERSION" --with "brotli==$BROTLI_VERSION" \
        pyftsubset "$1" --unicodes="$(echo "$CHARS" | tr -d ' ')" \
        --layout-features='*' --flavor=woff2 --output-file="$2" ||
        die "trimming failed: $(basename "$1")"
}

# Fail if the names on stdin (one per line) aren't exactly the six faces.
check_faces() {
    got=$(sort)
    # shellcheck disable=SC2086 # split the space-separated list into words
    want=$(printf '%s\n' $FACES | sort)
    [ "$got" = "$want" ] || die "expected faces:
$want
got:
$got"
}

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

verify() {
    [ -f "$SOURCES" ] || die "$SOURCES not found; run with --refresh to create it"
    # One "name url original-sha sha" line per font, from the "### <name>.woff2" sections.
    awk '
        /^### .*\.woff2$/ { name = substr($2, 1, length($2) - 6) }
        /^- URL: /        { url = $3 }
        /^- Original SHA-256: / { gsub(/`/, "", $4); original = $4 }
        /^- SHA-256: /    { gsub(/`/, "", $3); print name, url, original, $3 }
    ' "$SOURCES" >"$tmp/list"
    cut -d' ' -f1 "$tmp/list" | check_faces

    mkdir "$tmp/dl" "$tmp/original"
    while read -r name url original sha; do
        case $url in https://fonts.gstatic.com/*) ;; *) die "unexpected URL for $name: $url" ;; esac
        fetch "$url" "$tmp/original/$name.woff2"
        got=$(sha256 "$tmp/original/$name.woff2")
        [ "$got" = "$original" ] || die "$name.woff2: downloaded SHA-256 is $got, SOURCES.md says $original"
        trim_font "$tmp/original/$name.woff2" "$tmp/dl/$name.woff2"
        got=$(sha256 "$tmp/dl/$name.woff2")
        [ "$got" = "$sha" ] || die "$name.woff2: trimmed SHA-256 is $got, SOURCES.md says $sha"
        echo "ok  $name.woff2"
    done <"$tmp/list"

    mkdir -p "$FONTS"
    cp "$tmp"/dl/*.woff2 "$FONTS/"
    echo "All six fonts match $SOURCES."
}

refresh() {
    fetch "$CSS_URL" "$tmp/fonts.css"
    # One "name url" line per /* latin */ face.
    awk '
        /^\/\* .* \*\/$/       { subset = $2 }
        /font-family:/         { f = $0; sub(/.*font-family: */, "", f); gsub(/[\047";]/, "", f) }
        /font-weight:/         { w = $2; sub(/;/, "", w) }
        /src:/                 { u = $0; sub(/.*url\(/, "", u); sub(/\).*/, "", u) }
        /^}/ && subset == "latin" {
            name = tolower(f); gsub(/ /, "-", name)
            print name "-" w, u
        }
    ' "$tmp/fonts.css" >"$tmp/list"
    cut -d' ' -f1 "$tmp/list" | check_faces

    mkdir "$tmp/dl" "$tmp/original"
    while read -r name url; do
        case $url in https://fonts.gstatic.com/*.woff2) ;; *) die "unexpected URL for $name: $url" ;; esac
        fetch "$url" "$tmp/original/$name.woff2"
        check_woff2 "$tmp/original/$name.woff2"
        trim_font "$tmp/original/$name.woff2" "$tmp/dl/$name.woff2"
        echo "got $name.woff2"
    done <"$tmp/list"
    for family in bebasneue:bebas-neue barlow:barlow barlowcondensed:barlow-condensed; do
        fetch "$OFL_BASE/${family%%:*}/OFL.txt" "$tmp/dl/${family#*:}-OFL.txt"
        head -n 1 "$tmp/dl/${family#*:}-OFL.txt" | grep -q '^Copyright' ||
            die "${family#*:}-OFL.txt doesn't start with a copyright line"
        echo "got ${family#*:}-OFL.txt"
    done

    today=$(date +%Y-%m-%d)
    {
        echo "# Font sources"
        echo
        echo "Written by \`scripts/fetch_fonts.sh --refresh\`; don't edit by hand."
        echo "\`scripts/fetch_fonts.sh\` downloads the files below again, trims them and"
        echo "checks each SHA-256."
        echo
        echo "Each file is the \`/* latin */\` face from this Google Fonts stylesheet:"
        echo
        echo "$CSS_URL"
        echo
        echo "It's then trimmed with fonttools $FONTTOOLS_VERSION to the characters in its"
        echo "unicode-range below."
        echo
        echo "## Fonts"
        while read -r name url; do
            echo
            echo "### $name.woff2"
            echo
            echo "- URL: $url"
            echo "- Original SHA-256: \`$(sha256 "$tmp/original/$name.woff2")\`"
            echo "- SHA-256: \`$(sha256 "$tmp/dl/$name.woff2")\`"
            echo "- unicode-range: \`$CHARS\`"
            echo "- Downloaded: $today"
        done <"$tmp/list"
        echo
        echo "## Licenses"
        echo
        echo "All three families are under the SIL Open Font License, Version 1.1."
        echo "Each license file is the family's \`OFL.txt\` from the google/fonts"
        echo "repository, downloaded $today."
        for family in "Bebas Neue:bebasneue:bebas-neue" "Barlow:barlow:barlow" \
                      "Barlow Condensed:barlowcondensed:barlow-condensed"; do
            title=${family%%:*}
            rest=${family#*:}
            dir=${rest%%:*}
            file=${rest#*:}-OFL.txt
            echo
            echo "### $title"
            echo
            echo "- License: [$file]($file), from $OFL_BASE/$dir/OFL.txt"
            echo "- Copyright: $(head -n 1 "$tmp/dl/$file")"
        done
    } >"$tmp/SOURCES.md"

    mkdir -p "$FONTS"
    cp "$tmp"/dl/* "$tmp/SOURCES.md" "$FONTS/"
    echo "Updated $FONTS. Review the changes with: git diff -- $FONTS"
}

case ${1:-} in
    "") verify ;;
    --refresh) refresh ;;
    *) die "usage: $0 [--refresh]" ;;
esac
