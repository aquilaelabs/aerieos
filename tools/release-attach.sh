#!/usr/bin/env bash
# One release per tag, a draft until its owner publishes it, and every file
# on that one release. GitHub's release-by-tag endpoint does not answer for
# a draft, and `gh release view TAG` fell back to the drafts inconsistently:
# v0.9.0-dev.4797 ended with two drafts, the apps on one and the OS image on
# the other. So the release is looked up among every release, drafts
# included, by its tag; created as a draft when there is none (a dev tag a
# pre-release and never the latest); and each file is uploaded to it by its
# id, an asset of the same name replaced. Every job that attaches a file
# calls this, so they cannot disagree about which release is the tag's.
#
#   tools/release-attach.sh TAG [--notes FILE] [--title TITLE] [--publish-when-whole LIST [--as-sealed FILE]] [FILE...]
#
# Needs GH_TOKEN (what gh reads) and GITHUB_REPOSITORY. Prints the release's
# id, then each file as it lands. --notes and --title are used only when the
# release is made here; a release that exists keeps its own.
#
# A published release is what people downloaded: no file of it is replaced
# or added after, whatever job asks, and a job that asks ends with 4. One
# exception that changes nothing: where every file handed over is on the
# published release already, byte for byte, each is left as it is and this
# goes on, so the seal run again for a release that is out (which makes the
# same list and the same signature) passes and reaches its last step.
#
# --publish-when-whole LIST is the seal's last step (seal-release.yml):
# a dev build's release goes out by itself, and only once
# every file LIST names (.release-files, @VER@ the version, * a pattern) is
# on it, its signed list of files among them, which is made last. Two dev
# builds were published by hand from the git host's own page minutes after
# their tags, which checks nothing, and one of them never got its image.
# Whole, the draft is published and the line says so; a file still missing
# after RELEASE_WAIT_S is named, the release stays a draft and this exits 3.
# One published already is left as it is. A release that is not a dev build
# is never published here: its owner reads it first.
#
# --as-sealed FILE holds the draft, read again the moment before it goes
# out, to the files its list was signed over: FILE is what the seal left
# (tools/release-sign.py's sealed-assets), each listed file's name after the
# id GitHub kept it under. A file replaced since has another id, and a file
# added since is in no list: either is named, the release stays a draft and
# this exits 6, for the seal to be run again. A job of the tag's build run
# again while the seal hashed the files would otherwise publish bytes the
# list just signed does not name.
#
# What GitHub is asked is asked again where it did not answer (four times,
# RELEASE_RETRY_S apart), and an answer that never comes ends this with 5
# and nothing changed after it: no answer is never read as "no release",
# "a draft" or "published already". An upload that failed is sent again,
# what it left of the file taken off first.
set -euo pipefail

tag="${1:?tag}"; shift
notes="" title="$tag" whole="" sealed=""
files=()
while [ $# -gt 0 ]; do
    case "$1" in
        --notes) notes="$2"; shift 2 ;;
        --title) title="$2"; shift 2 ;;
        --publish-when-whole) whole="$2"; shift 2 ;;
        --as-sealed) sealed="$2"; shift 2 ;;
        *) files+=("$1"); shift ;;
    esac
done
repo="${GITHUB_REPOSITORY:?GITHUB_REPOSITORY}"

# ask ARGS...: what `gh api ARGS` answers, on stdout, asked again where it
# failed. Its failure is this script's end where it is called outright,
# and the caller's to pass on where it is called for its answer: an empty
# answer is GitHub's own word that there is nothing, never a call that
# failed.
ask() {
    local try out
    for try in 1 2 3 4; do
        if out="$(gh api "$@")"; then
            [ -z "$out" ] || printf '%s\n' "$out"
            return 0
        fi
        [ "$try" -lt 4 ] || break
        echo "release-attach: GitHub did not answer $1 (try $try of 4): asking again" >&2
        sleep "${RELEASE_RETRY_S:-15}"
    done
    echo "release-attach: GitHub did not answer $1, so nothing more is done for $tag: run this job again" >&2
    return 5
}

# The release with this tag, drafts included: every release listed, since
# GET /releases/tags/TAG does not see a draft. Nothing where there is none.
find_release() {
    local rows
    rows="$(ask "repos/$repo/releases?per_page=100" --paginate \
        --jq ".[] | select(.tag_name == \"$tag\") | .id")" || return 5
    printf '%s\n' "${rows%%$'\n'*}"
}

# Whether the release is a draft, in GitHub's own word: true or false.
is_draft() {
    local d
    d="$(ask "repos/$repo/releases/$id" --jq '.draft')" || return 5
    case "$d" in
        true|false) printf '%s\n' "$d" ;;
        *) echo "release-attach: GitHub did not say whether release $id is a draft (\"$d\")" >&2; return 5 ;;
    esac
}

# A draft published from GitHub's form with its tag field lost goes out
# under a name GitHub invents (untagged-ID) and a git tag of that name on the
# default branch (2 Nov, v0.9.0-dev.4818): nothing that reads releases by
# tag sees it, and the next job here would make a second release. One
# titled for this tag under such a name gets the tag back and the invented
# tag taken off, if the token may; its files and notes stay. Nothing where
# there is none, or where the token may not.
mend_untagged() {
    local row rid stray
    row="$(ask "repos/$repo/releases?per_page=100" --paginate \
        --jq ".[] | select(.name == \"$tag\" and (.tag_name | startswith(\"untagged-\"))) | \"\\(.id) \\(.tag_name)\"")" || return 5
    row="${row%%$'\n'*}"
    [ -n "$row" ] || return 0
    rid="${row%% *}"; stray="${row#* }"
    gh api --method PATCH "repos/$repo/releases/$rid" -f tag_name="$tag" >/dev/null || return 0
    gh api --method DELETE "repos/$repo/git/refs/tags/$stray" >/dev/null 2>&1 || true
    echo "release $rid was published as $stray: its tag set back to $tag" >&2
    echo "$rid"
}

# on_release FILE: whether the release carries a file of FILE's name with
# FILE's very bytes: by its size, then by the sha256 GitHub says of it, or,
# where it says none, by the file itself fetched and hashed. 1 where it
# does not, 5 where GitHub did not answer.
on_release() {
    local f="$1" name row aid size digest mine got try
    name="$(basename "$f")"
    row="$(ask "repos/$repo/releases/$id/assets?per_page=100" --paginate \
        --jq ".[] | select(.name == \"$name\") | \"\\(.id) \\(.size) \\(.digest // \"\")\"")" || return 5
    row="${row%%$'\n'*}"
    [ -n "$row" ] || return 1
    read -r aid size digest <<< "$row"
    [ "$size" = "$(stat -c %s "$f")" ] || return 1
    mine="$(sha256sum "$f")"; mine="${mine%% *}"
    if [ -n "$digest" ]; then
        [ "$digest" = "sha256:$mine" ]
        return
    fi
    got="$(mktemp)"
    for try in 1 2 3 4; do
        if gh api -H "Accept: application/octet-stream" "repos/$repo/releases/assets/$aid" > "$got"; then
            digest="$(sha256sum "$got")"; rm -f "$got"
            [ "${digest%% *}" = "$mine" ]
            return
        fi
        [ "$try" -lt 4 ] || break
        sleep "${RELEASE_RETRY_S:-15}"
    done
    rm -f "$got"
    echo "release-attach: GitHub did not hand over $name to compare, so nothing more is done for $tag: run this job again" >&2
    return 5
}

id="$(find_release)" || exit 5
[ -n "$id" ] || id="$(mend_untagged)" || exit 5
if [ -z "$id" ]; then
    pre=(--draft)
    # Any name after the version is a pre-release: -dev.N, -rc.N.
    case "$tag" in v*-*) pre+=(--prerelease --latest=false) ;; esac
    if [ -n "$notes" ]; then
        gh release create "$tag" --repo "$repo" --verify-tag "${pre[@]}" --title "$title" --notes-file "$notes" >/dev/null
    else
        gh release create "$tag" --repo "$repo" --verify-tag "${pre[@]}" --title "$title" --notes "AerieOS ${tag#v}: see CHANGELOG.md." >/dev/null
    fi
    # Created a moment ago, which the list may not show at once.
    for _ in 1 2 3 4 5 6; do
        id="$(find_release)" || exit 5
        [ -n "$id" ] && break
        sleep 5
    done
    [ -n "$id" ] || { echo "release-attach: made the release for $tag and cannot find it" >&2; exit 1; }
    echo "release $id made for $tag (a draft)"
else
    echo "release $id is $tag's"
    # A published release is what people downloaded: no file of it is
    # replaced or added after, whatever job asks. A re-run's files
    # go on a release cut again from a fixed commit.
    if [ "${#files[@]}" -gt 0 ]; then
        draft="$(is_draft)" || exit 5
        if [ "$draft" = false ]; then
            for f in "${files[@]}"; do
                rc=0
                on_release "$f" || rc=$?
                [ "$rc" != 5 ] || exit 5
                if [ "$rc" != 0 ]; then
                    echo "release-attach: $tag is published, and a published release's files are not changed: cut another ($(basename "$f") is not on it as this job made it)" >&2
                    exit 4
                fi
            done
            echo "release $id is published and carries ${#files[@]} of these very files already: nothing of it is changed"
            files=()
        fi
    fi
fi

for f in "${files[@]}"; do
    name="$(basename "$f")"
    sent=""
    for try in 1 2 3 4; do
        # An asset of the same name goes first: the uploads API refuses a
        # duplicate, and an upload that broke off leaves one of its name.
        same="$(ask "repos/$repo/releases/$id/assets?per_page=100" --paginate \
                    --jq ".[] | select(.name == \"$name\") | .id")" || exit 5
        for aid in $same; do
            ask --method DELETE "repos/$repo/releases/assets/$aid" >/dev/null || exit 5
        done
        if gh api --method POST -H "Content-Type: application/octet-stream" \
               "https://uploads.github.com/repos/$repo/releases/$id/assets?name=$name" --input "$f" >/dev/null; then
            sent=1
            break
        fi
        [ "$try" -lt 4 ] || break
        echo "release-attach: $name did not upload (try $try of 4): sending it again" >&2
        sleep "${RELEASE_RETRY_S:-15}"
    done
    [ -n "$sent" ] || { echo "release-attach: $name could not be uploaded to $tag's release: run this job again" >&2; exit 5; }
    echo "  $name"
done

[ -n "$whole" ] || exit 0
case "$tag" in
    v*-dev.*) ;;
    *) echo "release $id is not a dev build's: it stays a draft for its owner to read and publish"; exit 0 ;;
esac
ver="${tag#v}"
here="$(cd "$(dirname "$0")" && pwd)"
# The list read once before the wait, so one that cannot be read is said now.
bash "$here/release-missing.sh" "$whole" "$ver" >/dev/null || exit 2
count="$(bash "$here/release-missing.sh" "$whole" "$ver" | wc -l)"
missing=()
end=$(( $(date +%s) + ${RELEASE_WAIT_S:-900} ))
while :; do
    names="$(ask "repos/$repo/releases/$id/assets?per_page=100" --paginate --jq '.[].name')" || exit 5
    have=()
    [ -z "$names" ] || mapfile -t have <<< "$names"
    mapfile -t missing < <(bash "$here/release-missing.sh" "$whole" "$ver" "${have[@]}")
    [ "${#missing[@]}" -eq 0 ] && break
    [ "$(date +%s)" -lt "$end" ] || break
    sleep "${RELEASE_POLL_S:-30}"
done
if [ "${#missing[@]}" -gt 0 ]; then
    echo "release $id is not whole: ${missing[*]} still missing, so it stays a draft" >&2
    exit 3
fi
draft="$(is_draft)" || exit 5
if [ "$draft" = false ]; then
    echo "release $id was published already, whole now ($count files)"
    exit 0
fi
if [ -n "$sealed" ]; then
    [ -s "$sealed" ] || { echo "release-attach: $sealed names no file the list was signed over, so $tag stays a draft" >&2; exit 2; }
    now="$(ask "repos/$repo/releases/$id/assets?per_page=100" --paginate --jq '.[] | "\(.id) \(.name)"')" || exit 5
    moved=()
    while read -r aid name; do
        [ -n "$name" ] || continue
        grep -qxF -- "$aid $name" <<< "$now" || moved+=("$name (replaced or gone)")
    done < "$sealed"
    while read -r aid name; do
        case "$name" in ""|SHA256SUMS|SHA256SUMS.sig|*.sha256|*.attestation.jsonl) continue ;; esac
        awk -v n="$name" '$2 == n { found = 1 } END { exit !found }' "$sealed" || moved+=("$name (added)")
    done <<< "$now"
    if [ "${#moved[@]}" -gt 0 ]; then
        echo "release $id changed while its list was signed: ${moved[*]}. The list names other files than it carries now, so it stays a draft: run the seal again" >&2
        exit 6
    fi
fi
# The tag goes with it: GitHub drops a draft's tag patched without one.
# Asked again where it failed: a draft published twice is published once.
ask --method PATCH "repos/$repo/releases/$id" -F draft=false -F prerelease=true -f make_latest=false -f tag_name="$tag" >/dev/null || exit 5
echo "release $id published: whole ($count files)"
