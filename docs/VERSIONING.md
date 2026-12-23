# Ephor Versioning & Release Policy

Ephor follows **Semantic Versioning 2.0.0 (SemVer)** paired with **Conventional Commits** and a 3-branch promotion flow (`test` → `staging` → `main`).

## 1. Branch & Tag Matrix

| Branch | Purpose | Version / Git Tag | Docker Tags (GHCR) | GitHub Release |
| :--- | :--- | :--- | :--- | :--- |
| `test` | Active development | `X.Y.Z-dev` (no tag) | `:edge`, `:sha-<short>` | None |
| `staging` | Pre-production / RC | `vX.Y.Z-rc.N` | `:X.Y.Z-rc.N`, `:staging` | **Pre-release** (does not move `:latest`) |
| `main` | Production / Stable | `vX.Y.Z` | `:X.Y.Z`, `:X.Y`, `:latest` | **Official Release** + `.deb`/`.rpm` + Helm |

## 2. Increment Rules (Conventional Commits)

- `fix:` → **PATCH** (`0.1.0` → `0.1.1`)
- `feat:` → **MINOR** (`0.1.0` → `0.2.0`)
- `feat!:` or `BREAKING CHANGE:` → **MINOR** while on `0.x`; **MAJOR** from `1.0.0` onward (`1.0.0` → `2.0.0`)
- `chore:`, `docs:`, `refactor:`, `test:`, `ci:` → included in the next release without forcing a standalone bump.

## 3. Single Source of Truth (`VERSION`)

All version-bearing files are synchronized from `VERSION` via `scripts/version.py`:
- `VERSION` (SemVer 2.0.0)
- `pyproject.toml` (auto-converted to PEP 440, e.g. `0.1.0-dev` → `0.1.0.dev0`, `0.1.0-rc.1` → `0.1.0rc1`)
- `backend/__init__.py`
- `charts/ephor/Chart.yaml` (`version` & `appVersion`)
- `frontend/package.json`
- `packaging/nfpm.yaml`

CI runs `python3 scripts/version.py check` on every push and PR to guarantee zero drift.

## 4. Release Commands

```bash
# Inspect current version
python3 scripts/version.py show

# Cut a release candidate on staging
git checkout staging && git merge --ff-only test
python3 scripts/version.py bump rc
git commit -am "chore(release): prepare v$(cat VERSION)"
git tag "v$(cat VERSION)" && git push origin staging --tags

# Promote RC to stable release on main
git checkout main && git merge --ff-only staging
python3 scripts/version.py bump release
# Update CHANGELOG.md with release date
git commit -am "chore(release): release v$(cat VERSION)"
git tag "v$(cat VERSION)" && git push origin main --tags

# Open next development cycle on test
git checkout test && git merge --ff-only main
python3 scripts/version.py bump dev
git commit -am "chore(release): start $(cat VERSION) cycle"
git push origin test
```
