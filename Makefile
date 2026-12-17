BUMP_KIND :=

.PHONY: .check-git .check-uv .bump-version bump-major bump-minor bump-patch new-tag bake

.check-git:
	@command -v git >/dev/null 2>&1 || { echo "Error: 'git' is not installed or not in PATH." >&2; exit 1; }

.check-uv:
	@command -v uv >/dev/null 2>&1 || { echo "Error: 'uv' is not installed or not in PATH." >&2; exit 1; }

.bump-version: .check-git .check-uv
	@test -n "$(BUMP_KIND)" || { echo "Error: BUMP_KIND must be set (use bump-major, bump-minor, or bump-patch)." >&2; exit 1; }
	@echo "Bumping app version ($(BUMP_KIND))..."
	@uv tool run bump-my-version bump --no-tag --no-commit "$(BUMP_KIND)"

bump-major: BUMP_KIND=major
bump-major: .bump-version

bump-minor: BUMP_KIND=minor
bump-minor: .bump-version

bump-patch: BUMP_KIND=patch
bump-patch: .bump-version

new-tag: .check-git .check-uv
	@if [ -n "$$(git status --porcelain)" ]; then \
		echo "Error: working tree is not clean. Commit or stash changes before tagging." >&2; \
		exit 1; \
	fi
	@BRANCH=$$(git symbolic-ref --short HEAD 2>/dev/null || true); \
	if [ "$$BRANCH" != "main" ]; then \
		echo "Error: tags may only be created from 'main' (current branch: '$${BRANCH:-detached}')." >&2; \
		exit 1; \
	fi
	@git fetch origin main --tags
	@HEAD_SHA=$$(git rev-parse HEAD); \
	MAIN_SHA=$$(git rev-parse origin/main); \
	if [ "$$HEAD_SHA" != "$$MAIN_SHA" ]; then \
		echo "Error: HEAD ($$HEAD_SHA) does not match origin/main ($$MAIN_SHA). Pull/push first." >&2; \
		exit 1; \
	fi
	@VERSION=$$(uv tool run bump-my-version show current_version); \
	FILE_VERSION=$$(tr -d '[:space:]' < VERSION); \
	if [ "$$VERSION" != "$$FILE_VERSION" ]; then \
		echo "Error: .bumpversion.toml ($$VERSION) does not match VERSION ($$FILE_VERSION)." >&2; \
		exit 1; \
	fi; \
	TAG="v$$VERSION"; \
	if git rev-parse -q --verify "refs/tags/$$TAG" >/dev/null; then \
		echo "Error: tag '$$TAG' already exists locally." >&2; \
		exit 1; \
	fi; \
	if git ls-remote --exit-code --tags origin "refs/tags/$$TAG" >/dev/null 2>&1; then \
		echo "Error: tag '$$TAG' already exists on origin (GHCR releases are immutable)." >&2; \
		exit 1; \
	fi; \
	git tag -a "$$TAG" -m "Release $$VERSION" && \
	git push origin "refs/tags/$$TAG" && \
	echo "Pushed tag $$TAG"

bake:
	docker buildx bake
