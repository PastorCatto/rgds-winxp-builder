# The win4wine that XP images are built from: this upstream commit plus the RG DS
# patches. Sourced by scripts/06 and 07. Wine has no release between tags, so
# it is built on an x86-64 PC from this commit (in a checkout of it:
# WIN4WINE_RELEASE=1 wine/build.sh && scripts/wine-package.sh "$XP_LABEL"),
# and w4w too (GOARCH=arm64 go build, in w4w/).
XP_BASE=4046453fd91869053a9402550abe3b5566bfcfcd
XP_LABEL=master-${XP_BASE:0:7}
XP_PATCHES="$REPO_DIR/patches/$XP_LABEL"

# Mupen64Plus, built on a device by scripts/build-mupen64plus.sh.  The stamp is
# what a current build carries in its BUILD file.
MUPEN_VERSION=2.6.0
MUPEN_STAMP=$(cat "$REPO_DIR/scripts/build-mupen64plus.sh" \
    "$REPO_DIR/patches/mupen64plus-$MUPEN_VERSION"/*.patch | sha256sum)

# DSperate, likewise (scripts/build-dsperate.sh)
DSPERATE_STAMP=$(sha256sum < "$REPO_DIR/scripts/build-dsperate.sh")
