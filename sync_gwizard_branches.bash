#!/usr/bin/env bash
#
# Sync every branch clone that makes up goatgramps/core with GitHub, lowest
# branch first, then goatgramps/core:
#
#   standalone fixes (extracolumns, buttonswap, checkandrepair_checksumfix,
#     gedcomexport_danglingcitationfix, familysearchloginfix, attributefix,
#     and the awaiting_merge clones)
#   gwizard_filemerge -> gwizard_mediafix -> gwizard_citationfix
#     -> the record-source branches (WikiTree, NARA, FamilySearch, DPLA, ...)
#       -> goatgramps/core
#
# In each clone it:
#   0. with --black, runs "black ." so the reformatting is committed below,
#   1. commits changes to tracked files (untracked files are listed, never
#      added),
#   2. fetches origin, taking the remote's tags as they are (a release tag
#      deleted or moved on GitHub is deleted or moved locally too) and
#      dropping remote-tracking branches deleted on GitHub,
#   3. merges origin/<branch> (pull),
#   4. with --merge, merges the parent branch(es) from origin,
#   5. pushes.
#
# Going top-down means each branch is pushed before the branches below it
# fetch, so --merge picks up what was just pushed above.
#
# It stops at the first problem (a conflict, a clone on the wrong branch,
# a merge already in progress); fix it and run the script again, since
# repos already in sync are passed over quickly.
#
# Usage:
#   ./sync_gwizard_branches.bash [-m "commit message"] [--merge] [--black]
#
#   -m MESSAGE  Commit message for any repo with changes. Without it you are
#               asked for one in each repo that has changes.
#   --merge     Also merge each repo's parent branch(es) (see REPOS below).
#   --black     Run "black ." in each repo before committing. Files it
#               reformats are committed with the repo's other changes.
#

set -uo pipefail

# ------------------------------------------------------------
# Repos, in merge order: folder | branch | parent branches (for --merge)
# ------------------------------------------------------------
DEV="${GRAMPS_DEV:-/c/gramps_dev}"
REPOS=(
    # Standalone branches (no parent) merged into goatgramps/core
    "$DEV/gramps_extracolumns|extracolumns|"
    "$DEV/gramps_buttonswap|buttonswap|"
    "$DEV/gramps_checkandrepair_checksumfix|checkandrepair_checksumfix|"
    "$DEV/gramps_gedcomexport_danglingcitationfix|gedcomexport_danglingcitationfix|"
    "$DEV/gramps_familysearchloginfix|familysearchloginfix|"
    "$DEV/gramps_attributefix|attributefix|"
    # Standalone branches awaiting upstream merge
    "$DEV/awaiting_merge/gramps_descendantview|descendantview|"
    "$DEV/awaiting_merge/gramps_display_age|display_age|"
    "$DEV/awaiting_merge/gramps_gedcom_warning_improvements|gedcom_warning_improvements|"
    "$DEV/awaiting_merge/gramps_legacy_import|legacy_import|"
    "$DEV/awaiting_merge/gramps_thumbnail_reports|thumbnail_reports|"
    # GWizard branches. The archive branches from DPLA on are synced but not
    # yet merged into goatgramps/core (still in testing); add them to core's
    # list below when they are ready.
    "$DEV/gramps_gwizard_filemerge_plugin/gramps_gwizard_filemerge|gwizard_filemerge|"
    "$DEV/gramps_gwizard_mediafix_plugin/gramps_gwizard_mediafix|gwizard_mediafix|gwizard_filemerge"
    "$DEV/gramps_gwizard_citationfix_plugin/gramps_gwizard_citationfix|gwizard_citationfix|gwizard_mediafix"
    "$DEV/gramps_gwizard_wikitreemerge_plugin/gramps_gwizard_wikitree_merge|gwizard_wikitree_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_naramerge_plugin/gramps_gwizard_nara_merge|gwizard_nara_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_familysearch_merge_plugin/gramps_gwizard_familysearch_merge|gwizard_familysearch_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_dpla_merge_plugin/gramps_gwizard_dpla_merge|gwizard_dpla_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_europeana_merge_plugin/gramps_gwizard_europeana_merge|gwizard_europeana_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_geni_merge_plugin/gramps_gwizard_geni_merge|gwizard_geni_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_internetarchive_merge_plugin/gramps_gwizard_internetarchive_merge|gwizard_internetarchive_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_libraryofcongress_merge_plugin/gramps_gwizard_libraryofcongress_merge|gwizard_libraryofcongress_merge|gwizard_citationfix"
    "$DEV/goatgramps_core|goatgramps/core|extracolumns buttonswap checkandrepair_checksumfix gedcomexport_danglingcitationfix familysearchloginfix attributefix descendantview display_age gedcom_warning_improvements legacy_import thumbnail_reports gwizard_filemerge gwizard_mediafix gwizard_citationfix gwizard_wikitree_merge gwizard_nara_merge gwizard_familysearch_merge"
)

# ------------------------------------------------------------
# Options
# ------------------------------------------------------------
MESSAGE=""
MERGE_PARENTS=0
RUN_BLACK=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        -m)
            MESSAGE="${2:-}"
            shift 2
            ;;
        --merge)
            MERGE_PARENTS=1
            shift
            ;;
        --black)
            RUN_BLACK=1
            shift
            ;;
        -h | --help)
            sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *)
            echo "Unknown option: $1 (try --help)" >&2
            exit 2
            ;;
    esac
done

# Find black up front, so a missing install stops the run before any repo
# is touched. Falls back to "python -m black" when black is not on PATH.
BLACK=()
if [[ $RUN_BLACK -eq 1 ]]; then
    if command -v black > /dev/null 2>&1; then
        BLACK=(black)
    elif python -m black --version > /dev/null 2>&1; then
        BLACK=(python -m black)
    else
        echo "--black given, but black is not installed (pip install black)" >&2
        exit 2
    fi
    echo "Using $("${BLACK[@]}" --version | head -n 1)"
fi

pushd . > /dev/null || exit 1

fail() {
    echo
    echo "*** STOPPED in $(pwd): $*" >&2
    echo "*** Fix it there, then run the script again." >&2
    popd > /dev/null
    exit 1
}

# ------------------------------------------------------------
# One repo
# ------------------------------------------------------------
sync_repo() {
    local dir="$1" branch="$2" parents="$3"

    echo
    echo "=================================================================="
    echo "== $branch"
    echo "== $dir"
    echo "=================================================================="

    if [[ ! -d "$dir/.git" ]]; then
        echo "-- not a git clone here; skipped"
        return 0
    fi
    cd "$dir" || fail "cannot cd to $dir"

    local current
    current=$(git symbolic-ref --short -q HEAD)
    [[ "$current" == "$branch" ]] ||
        fail "on branch '${current:-detached HEAD}', expected '$branch'"

    local gitdir
    gitdir=$(git rev-parse --git-dir)
    [[ -f "$gitdir/MERGE_HEAD" ]] && fail "a merge is in progress (commit or abort it first)"
    [[ -d "$gitdir/rebase-merge" || -d "$gitdir/rebase-apply" ]] &&
        fail "a rebase is in progress"

    # 0. Format with black, so its changes are picked up by the commit below.
    if [[ $RUN_BLACK -eq 1 ]]; then
        echo "-- black ."
        "${BLACK[@]}" . || fail "black failed"
    fi

    # 1. Commit changes to tracked files.
    if [[ -n $(git status --porcelain --untracked-files=no) ]]; then
        git status --short --untracked-files=no
        local msg="$MESSAGE"
        if [[ -z "$msg" ]]; then
            read -r -p "Commit message for $branch (empty = skip this repo): " msg
            if [[ -z "$msg" ]]; then
                echo "-- skipped (uncommitted changes left as they are)"
                return 0
            fi
        fi
        git add -u || fail "git add failed"
        git commit -q -m "$msg" || fail "git commit failed"
        echo "-- committed: $msg"
    else
        echo "-- nothing to commit"
    fi
    local untracked
    untracked=$(git ls-files --others --exclude-standard)
    if [[ -n "$untracked" ]]; then
        echo "-- untracked files (not committed):"
        echo "$untracked" | sed 's/^/     /'
    fi

    # 2. Fetch. --force --tags --prune-tags make local tags match GitHub
    # (deleted release tags go, moved ones move); --prune drops
    # remote-tracking branches deleted on GitHub.
    git fetch origin --prune --prune-tags --tags --force ||
        fail "git fetch failed"

    # 3. Pull: merge what is on GitHub for this branch.
    if git rev-parse -q --verify "origin/$branch" > /dev/null; then
        git merge --no-edit "origin/$branch" || fail "merging origin/$branch conflicted"
    else
        echo "-- origin/$branch does not exist yet; it will be created by the push"
    fi

    # 4. Merge the parent branches.
    if [[ $MERGE_PARENTS -eq 1 && -n "$parents" ]]; then
        local parent
        for parent in $parents; do
            git merge --no-edit "origin/$parent" ||
                fail "merging origin/$parent conflicted"
        done
    fi

    # 5. Push if there is anything GitHub does not have.
    if ! git rev-parse -q --verify "origin/$branch" > /dev/null ||
        [[ -n $(git rev-list "origin/$branch..HEAD") ]]; then
        git push origin "HEAD:$branch" || fail "git push failed"
    else
        echo "-- already in sync with origin/$branch"
    fi
    return 0
}

# ------------------------------------------------------------
# All repos
# ------------------------------------------------------------
for entry in "${REPOS[@]}"; do
    IFS='|' read -r dir branch parents <<< "$entry"
    sync_repo "$dir" "$branch" "$parents"
done

echo
echo "All branches and goatgramps/core are in sync."
popd > /dev/null
