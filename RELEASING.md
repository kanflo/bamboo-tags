# Making a release

A release on GitHub has the shelf firmware, signed with the maintainer's key, and the portable
backend for Windows and macOS. The firmware is built and signed on the maintainer's computer, the
signing key never goes to GitHub. GitHub Actions builds the backend
([`.github/workflows/release.yml`](.github/workflows/release.yml)). Both are attached to a draft
release, which is public only when it is published.

## Once

- Install the [GitHub CLI](https://cli.github.com/) and log in: `gh auth login`.
- Tell `release.sh` the GitHub repository, eg. in your shell's profile:
  ```bash
  export GH_REPO=owner/bamboo-tags
  ```

## Each release

1. Commit everything and push `master` to GitHub.
2. Build the firmware from that commit in an ESP-IDF shell. It is signed with
   `esp32-tags/keys/signing_key.pem` by the build, see
   [Signed firmware](esp32-tags/README.md#signed-firmware):
   ```bash
   cd esp32-tags && idf.py build
   ```
3. Tag the commit. The message of the tag is the description of the release, a few lines of what is
   new are enough:
   ```bash
   git tag -a v1.0.0 -m "Temperature ranges on tags, the Windows version lives in the tray"
   git push github v1.0.0
   ```
   Pushing the tag starts the release workflow, which builds the Windows and macOS zips and attaches
   them to the draft release `v1.0.0`. It takes about 10 minutes, follow it in the Actions tab.
4. Attach the firmware to the same draft:
   ```bash
   ./release.sh --upload v1.0.0
   ```
   This also copies it to the backend's firmware folder and `release/`, as `./release.sh` without
   `--upload`. It refuses a build with uncommitted changes.
5. On GitHub, under Releases, open the draft. Check that it has the firmware (the OTA image, the USB
   image and the ELF file) and the zips for Windows and macOS (Apple silicon and Intel). Edit the
   description if you like, then publish it.

Steps 3 and 4 can be done in either order: whichever comes first makes the draft.

Once the release is published, backends with `[firmware] source = github` (the default) download its
firmware within 6 hours, or when the upgrade dialog is opened, and offer it in the web app.

## Notes

- A shelf only installs updates signed with the key of the firmware it runs. A shelf flashed with a
  release only takes later releases over the air, see
  [Signed firmware](esp32-tags/README.md#signed-firmware).
- The macOS app from GitHub is signed ad hoc. macOS asks to open it with Open Anyway in System
  Settings > Privacy & Security the first time, and for Local Network access again with each new
  version. A paid Apple Developer ID would avoid both.
- A test build of the zips, without a release: Actions tab, Release, Run workflow. The zips are
  then kept as artifacts of the run.
