# FreshAirIQ – HACS Beta Setup

Since 11 December 2026 FreshAirIQ is part of the HACS default list ([hacs/default#14118](https://github.com/hacs/default/pull/14118)).
Users install and update it through HACS (or the Marketplace from Home Assistant 2026.11) without adding a custom
repository. The owner notes below date from the beta phase and still describe the release flow.

## One-time setup for the repository owner

1. Create the GitHub repository `rupascha/freshairiq` and upload the complete contents of this repository to its default branch.
2. Keep the repository public while using the normal HACS custom-repository flow.
3. Open the repository's **Actions** tab and make sure GitHub Actions are enabled.
4. The included validation workflows should pass before a release is tagged.
5. Publish the current version by creating and pushing the tag that exactly matches `manifest.json`, prefixed with `v`. For this package that is `v0.25.0.35`.
6. `.github/workflows/release.yml` validates the project and then creates the matching GitHub Release automatically.

Example from a local Git checkout:

```bash
git add .
git commit -m "FreshAirIQ 0.25.0.35"
git push origin main
git tag v0.25.0.35
git push origin v0.25.0.35
```

For every later FreshAirIQ release:

1. Update the version consistently in the project (especially `custom_components/freshairiq/manifest.json`).
2. Commit and push the tested release.
3. Create a matching tag, for example `v0.25.0.38`, and push the tag.
4. Wait for **Publish FreshAirIQ release** to complete successfully.
5. HACS installations can then discover the new release as an update.

Never reuse or move an already published release tag to different code. Create a new version/tag for every hotfix.

## Installation for users

1. Open **HACS** (Home Assistant before 2026.11) or **Settings → Marketplace** (Home Assistant 2026.11 or newer).
2. Search for **FreshAirIQ**.
3. Download / install **FreshAirIQ**.
4. Restart Home Assistant.
5. Open **Settings → Devices & services → Add integration → FreshAirIQ**.
6. Complete the setup.

If the search does not find FreshAirIQ yet, the local HACS catalog has not been refreshed since the inclusion; it updates
itself regularly and after a restart of Home Assistant.

Beta testers who added `https://github.com/rupascha/freshairiq` as a custom repository need to change nothing: the
installation, its configuration and its data stay, and updates keep arriving through HACS. When a newer FreshAirIQ
release is published, HACS can surface it as an available update. Home Assistant should be restarted when HACS requests
it after an integration update.

## Beta release discipline

For the first external installations, keep releases small and reversible. Publish only versions that passed the repository validation. If a regression is found, fix it in a new version rather than replacing an existing GitHub Release or tag. This makes every tester installation traceable to an exact FreshAirIQ version.
