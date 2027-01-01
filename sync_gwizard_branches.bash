#!/usr/bin/env bash
#
# Sync every branch clone that makes up goatgramps/core with GitHub, lowest
# branch first, then goatgramps/core:
#
#   standalone fixes (extracolumns, buttonswap, checkandrepair_checksumfix,
#     gedcomexport_danglingcitationfix, citationmerge_danglingfix,
#     gedcomimport_datequalifierfix, familysearchloginfix, attributefix,
#     aio_README_fix, gspell_fix, and the awaiting_merge clones)
#   gwizard_filemerge -> gwizard_mediafix -> gwizard_citationfix
#     -> the record-source branches (WikiTree, NARA, FamilySearch, DPLA, ...)
#   gwizard_mediafix -> mediafix_dataentry
#   gwizard_citationfix -> citation_dataentry
#       -> goatgramps/core
#
# The data-entry branches hold everything in Media Fix / Citation Fix plus the
# changes to Gramps' own entry forms, so goatgramps/core merges them instead
# of gwizard_mediafix and gwizard_citationfix.
#
# In each clone it:
#   -  stops if tools.gpr.py registers a plugin file git is not tracking (a
#      new file that still needs "git add"), before committing and again
#      before pushing,
#   0. with --black, runs "black ." so the reformatting is committed below,
#   1. commits changes to tracked files (untracked files are listed, never
#      added),
#   2. fetches origin, taking the remote's tags as they are (a release tag
#      deleted or moved on GitHub is deleted or moved locally too) and
#      dropping remote-tracking branches deleted on GitHub,
#   3. merges origin/<branch> (pull),
#   4. with --merge, merges the parent branch(es) from origin (a conflict
#      only in tools.gpr.py / POTFILES.in / POTFILES.skip is resolved by
#      keeping this branch's entries and applying the parent's changes),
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
    "$DEV/gramps_citationmerge_danglingfix|citationmerge_danglingfix|"
    "$DEV/gramps_gedcomimport_datequalifierfix|gedcomimport_datequalifierfix|"
    "$DEV/gramps_familysearchloginfix|familysearchloginfix|"
    "$DEV/gramps_attributefix|attributefix|"
    "$DEV/gramps_aio_README_fix|aio_README_fix|"
    "$DEV/gramps_gspellfix|gspell_fix|"
    # Standalone branches awaiting upstream merge
    "$DEV/awaiting_merge/gramps_descendantview|descendantview|"
    "$DEV/awaiting_merge/gramps_display_age|display_age|"
    "$DEV/awaiting_merge/gramps_gedcom_warning_improvements|gedcom_warning_improvements|"
    "$DEV/awaiting_merge/gramps_legacy_import|legacy_import|"
    "$DEV/awaiting_merge/gramps_thumbnail_reports|thumbnail_reports|"
    # GWizard branches. Every gwizard_<archive>_merge branch is also listed
    # as a parent of goatgramps/core below.
    "$DEV/gramps_gwizard_filemerge_plugin/gramps_gwizard_filemerge|gwizard_filemerge|"
    "$DEV/gramps_gwizard_mediafix_plugin/gramps_gwizard_mediafix|gwizard_mediafix|gwizard_filemerge"
    "$DEV/gramps_medifix_dataentry|mediafix_dataentry|gwizard_mediafix"
    "$DEV/gramps_gwizard_citationfix_plugin/gramps_gwizard_citationfix|gwizard_citationfix|gwizard_mediafix"
    "$DEV/gramps_citationfix_dataentry|citation_dataentry|gwizard_citationfix"
    "$DEV/gramps_gwizard_wikitreemerge_plugin/gramps_gwizard_wikitree_merge|gwizard_wikitree_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_naramerge_plugin/gramps_gwizard_nara_merge|gwizard_nara_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_familysearch_merge_plugin/gramps_gwizard_familysearch_merge|gwizard_familysearch_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_dpla_merge_plugin/gramps_gwizard_dpla_merge|gwizard_dpla_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_europeana_merge_plugin/gramps_gwizard_europeana_merge|gwizard_europeana_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_geni_merge_plugin/gramps_gwizard_geni_merge|gwizard_geni_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_internetarchive_merge_plugin/gramps_gwizard_internetarchive_merge|gwizard_internetarchive_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_libraryofcongress_merge_plugin/gramps_gwizard_libraryofcongress_merge|gwizard_libraryofcongress_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_wikidata_merge_plugin/gramps_gwizard_wikidata_merge|gwizard_wikidata_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_canadiana_merge_plugin/gramps_gwizard_canadiana_merge|gwizard_canadiana_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_openarchives_merge_plugin/gramps_gwizard_openarchives_merge|gwizard_openarchives_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_portaleantenati_merge_plugin/gramps_gwizard_portaleantenati_merge|gwizard_portaleantenati_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_genealogieonline_merge_plugin/gramps_gwizard_genealogieonline_merge|gwizard_genealogieonline_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_vaopendata_merge_plugin/gramps_gwizard_vaopendata_merge|gwizard_vaopendata_merge|gwizard_citationfix"
    "$DEV/gramps_gwizard_usgenweb_merge_plugin/gramps_gwizard_usgenweb_merge|gwizard_usgenweb_merge|gwizard_citationfix"
    "$DEV/goatgramps_core|goatgramps/core|extracolumns buttonswap checkandrepair_checksumfix gedcomexport_danglingcitationfix citationmerge_danglingfix gedcomimport_datequalifierfix familysearchloginfix attributefix aio_README_fix gspell_fix descendantview display_age gedcom_warning_improvements legacy_import thumbnail_reports gwizard_filemerge mediafix_dataentry citation_dataentry gwizard_wikitree_merge gwizard_nara_merge gwizard_familysearch_merge gwizard_dpla_merge gwizard_europeana_merge gwizard_geni_merge gwizard_internetarchive_merge gwizard_libraryofcongress_merge gwizard_wikidata_merge gwizard_canadiana_merge gwizard_openarchives_merge gwizard_portaleantenati_merge gwizard_genealogieonline_merge gwizard_vaopendata_merge gwizard_usgenweb_merge"
)

# Files every GWizard branch adds its own entries to. When merging a parent
# conflicts only in these, the conflict is resolved by keeping this branch's
# entries and applying what the parent added, changed or removed (see
# resolve_registries below). Any other conflict still stops the script.
REGISTRY_FILES=(
    gramps/plugins/tool/tools.gpr.py
    po/POTFILES.in
    po/POTFILES.skip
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
# Resolve a stopped merge of origin/$1 whose conflicts are all in
# REGISTRY_FILES. Starts from this branch's version of each file (HEAD) and
# applies the parent's changes since the merge base (every merge base, when
# there is more than one). A registry file git merged without a conflict
# keeps git's result:
#   tools.gpr.py  - register() blocks the parent added are added (tools and
#                   record sources just before the Multi-Archive Record
#                   Scan, citation sources after the last citation source:
#                   the GWizard menu order); blocks it changed are taken
#                   from the parent where this branch left them alone;
#                   blocks it removed are removed.
#   POTFILES.*    - lines the parent removed (for example a renamed file's
#                   old path) are removed; lines it added are added after
#                   the nearest line above them that this branch has.
# Returns non-zero (leaving the merge stopped) if anything else conflicts or
# the result does not look right.
# ------------------------------------------------------------
resolve_registries() {
    local parent="$1" f
    local conflicted
    local -a files
    conflicted=$(git diff --name-only --diff-filter=U)
    [[ -n "$conflicted" ]] || return 1
    while IFS= read -r f; do
        [[ " ${REGISTRY_FILES[*]} " == *" $f "* ]] || return 1
    done <<< "$conflicted"
    mapfile -t files <<< "$conflicted"

    echo "-- conflicts only in the registry files; applying origin/$parent's changes"
    python - "origin/$parent" "${files[@]}" << 'PY' || return 1
import re
import subprocess
import sys

theirs_rev, paths = sys.argv[1], sys.argv[2:]
# A chain of merged branches can have several merge bases, and one of them may
# predate a block or line the others have, so all of them are compared.
base_revs = subprocess.run(
    ["git", "merge-base", "--all", "HEAD", theirs_rev],
    capture_output=True,
    check=True,
    encoding="utf-8",
).stdout.split()
GPR = "gramps/plugins/tool/tools.gpr.py"
SEP = "# " + "-" * 72


def show(rev, path):
    return subprocess.run(
        ["git", "show", f"{rev}:{path}"],
        capture_output=True,
        check=True,
        encoding="utf-8",
    ).stdout


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def blocks(text):
    lines = text.split("\n")
    starts = [
        i
        for i in range(len(lines) - 1)
        if lines[i] == SEP and lines[i + 1].startswith("#") and lines[i + 1] != SEP
    ]
    out = ["\n".join(lines[: starts[0]])]
    for a, b in zip(starts, starts[1:] + [len(lines)]):
        out.append("\n".join(lines[a:b]))
    return out


def block_id(block):
    m = re.search(r'\bid="([^"]+)"', block)
    return m.group(1) if m else None


def resolve_gpr():
    ours = blocks(show("HEAD", GPR))
    base = {}
    for rev in base_revs:
        for b in blocks(show(rev, GPR)):
            if block_id(b):
                base.setdefault(block_id(b), set()).add(b)
    theirs = {block_id(b): b for b in blocks(show(theirs_rev, GPR)) if block_id(b)}
    gone = [i for i in base if i not in theirs]
    changed = [i for i in theirs if i in base and theirs[i] not in base[i]]
    ours = [b for b in ours if block_id(b) not in gone]
    ours = [
        theirs[block_id(b)]
        if block_id(b) in changed and b in base[block_id(b)]
        else b
        for b in ours
    ]
    have = {block_id(b) for b in ours}
    new = [b for i, b in theirs.items() if i not in have and i not in base]
    cite = [b for b in new if block_id(b).endswith("citesource")]
    tools = [b for b in new if b not in cite]
    ids = [block_id(b) for b in ours]
    if tools:
        i = ids.index("gwizardrecordscan")
        ours[i:i] = tools
        ids = [block_id(b) for b in ours]
    if cite:
        last = max(k for k, x in enumerate(ids) if x and x.endswith("citesource"))
        ours[last + 1 : last + 1] = cite
    text = "\n".join(ours)
    compile(text, GPR, "exec")  # stop on a broken result
    found = re.findall(r'\bid="([^"]+)"', text)
    dup = sorted({x for x in found if found.count(x) > 1})
    if dup:
        sys.exit("duplicate plugin ids after resolving: %s" % ", ".join(dup))
    write(GPR, text)
    print(
        "   %s: added %s; removed %s"
        % (
            GPR,
            ", ".join(block_id(b) for b in new) or "nothing",
            ", ".join(gone) or "nothing",
        )
    )


def resolve_list(path):
    ours = show("HEAD", path).split("\n")
    theirs = show(theirs_rev, path).split("\n")
    base = {x for rev in base_revs for x in show(rev, path).split("\n")}
    gone = {x for x in base - set(theirs) if x}
    removed = sum(1 for x in ours if x in gone)
    ours = [x for x in ours if x not in gone]
    have = set(ours)
    added = 0
    for k, line in enumerate(theirs):
        if line and line not in have:
            prev = next((theirs[j] for j in range(k - 1, -1, -1) if theirs[j] in have), None)
            ours.insert(ours.index(prev) + 1 if prev is not None else len(ours), line)
            have.add(line)
            added += 1
    write(path, "\n".join(ours))
    print("   %s: added %d line(s), removed %d" % (path, added, removed))


for path in paths:
    resolve_gpr() if path == GPR else resolve_list(path)
PY
    git add -- "${files[@]}" || return 1
    [[ -z $(git diff --name-only --diff-filter=U) ]] || return 1
    git commit -q --no-edit || return 1
    echo "-- merged origin/$parent (registry files resolved)"
}

# ------------------------------------------------------------
# Stop if tools.gpr.py registers a plugin file (fname="...") git is not
# tracking. The commit below takes only tracked files, so tools.gpr.py would
# be pushed without the new file, and Gramps then prints "Python file ...
# does not exist" for every plugin load, which fails the build.
# ------------------------------------------------------------
check_registered_files() {
    local dir="gramps/plugins/tool"
    [[ -f "$dir/tools.gpr.py" ]] || return 0
    local tracked name untracked
    local -a missing=()
    tracked=$'\n'$(git ls-files -- "$dir")$'\n'
    while IFS= read -r name; do
        [[ "$tracked" == *$'\n'"$dir/$name"$'\n'* ]] || missing+=("$dir/$name")
    done < <(sed -nE "s/^[[:space:]]*fname[[:space:]]*=[[:space:]]*[\"']([^\"']+)[\"'].*/\1/p" \
        "$dir/tools.gpr.py" | sort -u)
    [[ ${#missing[@]} -gt 0 ]] || return 0

    echo "-- registered in $dir/tools.gpr.py but not in git:" >&2
    for name in "${missing[@]}"; do
        if [[ -f "$name" ]]; then
            echo "     $name" >&2
        else
            echo "     $name (not on disk either)" >&2
        fi
    done
    untracked=$(git ls-files --others --exclude-standard -- gramps)
    if [[ -n "$untracked" ]]; then
        echo "-- all untracked files under gramps/ (helpers and tests may be needed too):" >&2
        echo "$untracked" | sed 's/^/     /' >&2
    fi
    fail "'git add' the new files (or remove their register() blocks)"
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

    # Before committing, so tools.gpr.py never goes in without its files.
    check_registered_files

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
            if ! git merge --no-edit "origin/$parent"; then
                resolve_registries "$parent" ||
                    fail "merging origin/$parent conflicted"
            fi
        done
    fi

    # Again before pushing, in case a merge brought in the same gap.
    check_registered_files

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
