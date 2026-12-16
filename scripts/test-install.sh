#!/usr/bin/env bash
# Run the clean-install smoke test locally.
#
# Builds tests/install-smoke/Dockerfile against the current working tree.
# The build itself is the test — see the long comment in that Dockerfile.
# Exits 0 on success, non-zero if Docker is missing or any check fails.
#
# Usage:
#   ./scripts/test-install.sh
#
# This is what CI runs (.github/workflows/install-smoke.yml). Keep the two
# in lockstep — anything the workflow needs that's not here is a smell.

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$HERE/.." && pwd)"
DOCKERFILE="$REPO_ROOT/tests/install-smoke/Dockerfile"
IMAGE_TAG="${CCC_INSTALL_SMOKE_TAG:-ccc-install-smoke:local}"

if ! command -v docker >/dev/null 2>&1; then
  cat >&2 <<'EOF'
test-install: docker is not installed or not on PATH.

This script intentionally does NOT auto-install Docker — surprising the user
with a heavyweight install is worse than failing fast. Options:

  - macOS:  install Docker Desktop or `brew install --cask orbstack`
  - Linux:  follow https://docs.docker.com/engine/install/

Then re-run: ./scripts/test-install.sh

(CI runs this on ubuntu-latest, which ships with Docker pre-installed, so
the workflow will still validate every push regardless of local setup.)
EOF
  exit 1
fi

if [ ! -f "$DOCKERFILE" ]; then
  echo "test-install: $DOCKERFILE not found — wrong checkout?" >&2
  exit 1
fi

echo "test-install: building $IMAGE_TAG from $REPO_ROOT"
echo "test-install: dockerfile = $DOCKERFILE"

# Build from the current working tree, filtered by .dockerignore. --pull
# keeps the public Debian base image fresh.
build_args=(build --pull -f "$DOCKERFILE" -t "$IMAGE_TAG" "$REPO_ROOT")

if [[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]; then
  smoke_tmp=$(mktemp -d)
  trap 'rm -rf -- "$smoke_tmp"' EXIT

  if ! docker "${build_args[@]}" 2>&1 | tee "$smoke_tmp/build.log"; then
    # GitHub-hosted runners supply a Docker Hub credential. If Docker Hub
    # rejects the credential or locks out the login, retry the public build
    # with an isolated config.
    token_error='^ERROR: failed to build:.*failed to fetch oauth token:.*https://auth\.docker\.io/token(\?[^[:space:]]*)?:?[[:space:]]+'
    rejected_login='401 Unauthorized|429 Too Many Requests: too many failed login attempts'
    if ! grep -Eq "${token_error}(${rejected_login})" "$smoke_tmp/build.log"; then
      exit 1
    fi

    echo "test-install: Docker Hub rejected the runner credential; retrying anonymously"
    mkdir "$smoke_tmp/docker"
    # An explicit empty Docker Hub entry prevents default credential helper discovery.
    printf '%s\n' '{"auths":{"https://index.docker.io/v1/":{}}}' > "$smoke_tmp/docker/config.json"
    docker --config "$smoke_tmp/docker" "${build_args[@]}"
  fi
else
  docker "${build_args[@]}"
fi

echo "test-install: OK (image: $IMAGE_TAG)"
