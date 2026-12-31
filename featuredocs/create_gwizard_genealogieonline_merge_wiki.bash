#!/usr/bin/env bash

# ---------------------------------------------------------------------------
# create_gwizard_genealogieonline_merge_wiki.bash -- wiki build script for GWizard Genealogie Online Merge
# ---------------------------------------------------------------------------

set -euo pipefail

# ---- Feature values ------------------------------------------------------
FEATURE="gwizard_genealogieonline_merge"

# Name shown in the wiki page's infobox and intro.
PLUGIN_DISPLAY_NAME="GWizard Genealogie Online Merge"

# Branch the feature was started from.
PARENT_BRANCH="gwizard_citationfix"
# ---------------------------------------------------------------------------

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

CHANGED_FILE="${CHANGED_FILE:-changed_files.txt}"

INITIAL_EXISTS=0
if [[ -f "$CHANGED_FILE" ]]; then
    INITIAL_EXISTS=1
fi

echo "Generating $CHANGED_FILE …"
git diff --name-only origin/"$PARENT_BRANCH"...HEAD > "$CHANGED_FILE"

cleanup_changed_files() {
    if [[ $INITIAL_EXISTS -eq 0 ]]; then
        rm -f "$CHANGED_FILE"
    fi
}
trap cleanup_changed_files EXIT

python "$REPO_ROOT/featuredocs/build_feature_docs.py" \
    "$FEATURE" \
    --parent "$PARENT_BRANCH" \
    --filelist "$CHANGED_FILE" \
    --prepare

python "$REPO_ROOT/featuredocs/build_feature_docs.py" \
    "$FEATURE" \
    --plugin-display-name "$PLUGIN_DISPLAY_NAME" \
    --parent "$PARENT_BRANCH" \
    --build

echo "All steps completed for feature '$FEATURE'."
