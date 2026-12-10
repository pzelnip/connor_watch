#!/bin/sh
# Download the self-hosted fonts into docs/fonts/. Works from any directory.
#
#   ./scripts/fetch_fonts.sh            Download the six files listed in
#                                       docs/fonts/SOURCES.md and check each
#                                       SHA-256 against it. On any failure
#                                       nothing in docs/fonts/ changes.
#   ./scripts/fetch_fonts.sh --refresh  Ask Google Fonts for its current
#                                       files, download them and the OFL.txt
#                                       licenses, and rewrite SOURCES.md.
#                                       Review the result with `git diff`.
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
    # One "name url sha" line per font, from the "### <name>.woff2" sections.
    awk '
        /^### .*\.woff2$/ { name = substr($2, 1, length($2) - 6) }
        /^- URL: /        { url = $3 }
        /^- SHA-256: /    { gsub(/`/, "", $3); print name, url, $3 }
    ' "$SOURCES" >"$tmp/list"
    cut -d' ' -f1 "$tmp/list" | check_faces

    mkdir "$tmp/dl"
    while read -r name url sha; do
        case $url in https://fonts.gstatic.com/*) ;; *) die "unexpected URL for $name: $url" ;; esac
        fetch "$url" "$tmp/dl/$name.woff2"
        got=$(sha256 "$tmp/dl/$name.woff2")
        [ "$got" = "$sha" ] || die "$name.woff2: SHA-256 is $got, SOURCES.md says $sha"
        echo "ok  $name.woff2"
    done <"$tmp/list"

    mkdir -p "$FONTS"
    cp "$tmp"/dl/*.woff2 "$FONTS/"
    echo "All six fonts match $SOURCES."
}

refresh() {
    fetch "$CSS_URL" "$tmp/fonts.css"
    # One "name url unicode-range" line per /* latin */ face.
    awk '
        /^\/\* .* \*\/$/       { subset = $2 }
        /font-family:/         { f = $0; sub(/.*font-family: */, "", f); gsub(/[\047";]/, "", f) }
        /font-weight:/         { w = $2; sub(/;/, "", w) }
        /src:/                 { u = $0; sub(/.*url\(/, "", u); sub(/\).*/, "", u) }
        /unicode-range:/       { r = $0; sub(/.*unicode-range: */, "", r); sub(/;.*/, "", r) }
        /^}/ && subset == "latin" {
            name = tolower(f); gsub(/ /, "-", name)
            print name "-" w, u, r
        }
    ' "$tmp/fonts.css" >"$tmp/list"
    cut -d' ' -f1 "$tmp/list" | check_faces

    mkdir "$tmp/dl"
    while read -r name url range; do
        case $url in https://fonts.gstatic.com/*.woff2) ;; *) die "unexpected URL for $name: $url" ;; esac
        fetch "$url" "$tmp/dl/$name.woff2"
        check_woff2 "$tmp/dl/$name.woff2"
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
        echo "\`scripts/fetch_fonts.sh\` downloads the files below again and checks"
        echo "each SHA-256."
        echo
        echo "Each file is the \`/* latin */\` face from this Google Fonts stylesheet:"
        echo
        echo "$CSS_URL"
        echo
        echo "## Fonts"
        while read -r name url range; do
            echo
            echo "### $name.woff2"
            echo
            echo "- URL: $url"
            echo "- SHA-256: \`$(sha256 "$tmp/dl/$name.woff2")\`"
            echo "- unicode-range: \`$range\`"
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
