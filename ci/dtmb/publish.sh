#!/usr/bin/env bash
set -euo pipefail
tag=v2.4.1
image=ghcr.io/iu-yang1/openwebrx-advanced
local_image=openwebrx-advanced:$tag
bundle=packages/openwebrx-$tag-docker-full-local-amd64
for dir in packages/*; do (cd "$dir" && sha256sum -c SHA256SUMS); done
mkdir assets
cp packages/openwebrx-$tag-resolute-full/*.tar.gz assets/
tar -czf assets/openwebrx-$tag-bookworm-update-amd64.tar.gz -C packages/openwebrx-dtmb-bookworm-amd64 .
tar -czf assets/openwebrx-$tag-resolute-update-amd64.tar.gz -C packages/openwebrx-$tag-update-resolute-amd64 .
cp "$bundle/openwebrx-advanced-amd64.tar.gz" "assets/openwebrx-advanced-$tag-amd64.tar.gz"
tar --exclude=openwebrx-advanced-amd64.tar.gz -czf assets/docker-config-$tag.tar.gz -C "$bundle" .
(cd assets && sha256sum *.tar.gz > SHA256SUMS)

docker load -i "$bundle/openwebrx-advanced-amd64.tar.gz"
id=$(docker inspect --format '{{.Id}}' "$local_image")
test "$id" = "$(jq -r '.[0].Id' "$bundle/image-inspect.json")"
echo "$GH_TOKEN" | docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
trap 'docker logout ghcr.io' EXIT
if gh release view "$tag" --json isDraft,targetCommitish > existing.json; then
    # Only replace the original v2.4.1 build or retry this same publication.
    original=e4da479756e82f7af6235f1edc632d5e5ca5a28a
    jq -e --arg sha "$GITHUB_SHA" --arg old "$original" '.targetCommitish == $sha or .targetCommitish == $old' existing.json
    ref_sha=$(gh api "repos/$GH_REPO/git/ref/tags/$tag" --jq .object.sha)
    if [[ "$ref_sha" != "$GITHUB_SHA" ]]; then
        test "$ref_sha" = "$original"
        gh api --method PATCH "repos/$GH_REPO/git/refs/tags/$tag" -f sha="$GITHUB_SHA" -F force=false
    fi
    gh release upload "$tag" assets/* --clobber
else
    gh release create "$tag" --target "$GITHUB_SHA" --draft --title "OpenWebRX-Advanced $tag — Receiver layout and theme fixes" --notes-file ci/dtmb/release.md assets/*
fi
gh release view "$tag" --json assets --jq '.assets[] | [.digest,.name] | @tsv' > uploaded
test "$(wc -l < uploaded)" -eq "$(ls assets | wc -l)"
while read -r digest file; do
    echo "${digest#sha256:}  assets/$file" | sha256sum -c -
done < uploaded
for version in "$tag" latest; do
    docker tag "$local_image" "$image:$version"
    docker push "$image:$version"
    docker pull "$image:$version"
    test "$(docker inspect --format '{{.Id}}' "$image:$version")" = "$id"
done
ref=$(docker inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$local_image" | grep "^$image@sha256:" | head -1)
echo "$ref" | tee -a "$GITHUB_STEP_SUMMARY"
cp ci/dtmb/release.md notes
printf '\nPinned image: `%s`\n' "$ref" >>notes
gh release edit "$tag" --target "$GITHUB_SHA" --notes-file notes --draft=false --latest
gh release view "$tag" --json url,isDraft,targetCommitish,tagName,assets --jq '{url,isDraft,targetCommitish,tagName,files:[.assets[].name]}'
if DOCKER_CONFIG=$(mktemp -d) docker manifest inspect "$image:$tag" >/dev/null; then
    echo "Anonymous GHCR access verified"
else
    echo "::warning::Anonymous access not verified. Check package visibility."
fi
