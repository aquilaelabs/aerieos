#!/usr/bin/env bash
# Whether the browser suites have passed already on the very commit a dev
# build's tag names, in a release rehearsal: prints that run's address, or
# nothing. A dev build is tagged only on a commit a rehearsal passed on, and
# the tag then ran the same suites over the same files again, two hours in
# which nothing else of the release was built.
#
#   tools/release-rehearsed.sh TAG COMMIT     (GITHUB_REPOSITORY and a GH_TOKEN that reads Actions)
#
# Proof is a run of release-rehearsal.yml in this repository, started by
# hand, on this commit, whose own suites job passed: the commit is the same,
# so the workflow and the tests it ran are the tag's own. A stable release,
# a release candidate, and anything that cannot be read print nothing, and
# the suites run. Always exit 0: a question that failed is no proof and no
# failure. Why is said on stderr.
set -u

tag="${1:-}"
commit="${2:-}"
say() { echo "$1" >&2; }
[[ "$tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+-dev\.[0-9]+$ ]] \
    || { say "$tag is no dev build: its suites run"; exit 0; }
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || { say "no commit to ask about: the suites run"; exit 0; }
api="repos/${GITHUB_REPOSITORY:?}/actions"
ids="$(gh api "$api/workflows/release-rehearsal.yml/runs?head_sha=$commit&status=success&per_page=20" \
    --jq '.workflow_runs[] | select(.event == "workflow_dispatch" and .conclusion == "success" and .head_sha == "'"$commit"'") | .id')" \
    || { say "the rehearsals of $commit could not be read: the suites run"; exit 0; }
for id in $ids; do
    [[ "$id" =~ ^[0-9]+$ ]] || continue
    got="$(gh api "$api/runs/$id/jobs?filter=latest&per_page=100" \
        --jq '.jobs[] | select(.name == "suites / dashboard") | .conclusion')" || continue
    if [ "$got" = success ]; then
        say "the suites passed on $commit in rehearsal $id"
        echo "https://github.com/$GITHUB_REPOSITORY/actions/runs/$id"
        exit 0
    fi
done
say "no rehearsal's suites passed on $commit: they run"
