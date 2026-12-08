# SpotLabs maintenance

SpotLabs, the Spotify client, Spicetify and downloader dependencies have independent update paths. Review them about every three months and when a compatibility or security issue requires it. Record the exact tested Spotify, Spicetify and Marketplace builds in `compatibility.json` and pin download hashes in `dependencies.json`. Use a clean source revision and a dated SpotLabs release `vYY.M.D`. Leave unknown hosts outside approval until their installation and desktop behavior have been verified.

## Windows Spotify

Run these commands from a v26.12.8 ZIP extraction or `%LOCALAPPDATA%\SpotLabs` with Windows PowerShell after closing Spotify for a version change.

```powershell
./packaging/Manage-Spotify.ps1 Status
./packaging/Manage-Spotify.ps1 Prepare -Version 1.3.12.2781 -AllowPreview
./packaging/Manage-Spotify.ps1 Install -Version 1.3.11.2657 -Installer 'C:\path\SpotifySetup.exe' -Consent
./packaging/Manage-Spotify.ps1 Rollback -Consent
./packaging/Manage-Spotify.ps1 Recover -Consent
```

`Prepare` verifies the installer without running it. A retained installer must declare the exact requested product version and have a valid Spotify AB Authenticode signature. The manager also checks Windows x64 and verifies the real installed executable and resources after replacement. For supported per-user installations it keeps a prior snapshot and restores the Spotify user settings. Recovery records are in `%APPDATA%\SpotLabs-Spotify-Recovery`. The vendor download currently pinned for Windows is the `1.3.12.2781` preview bootstrapper. The older `1.3.11.2657` requires a compatible, genuine retained installer. Repair SpotLabs after changing Spotify versions.

Windows package locking is unavailable for this Authenticode-verified integration. Spicetify's Windows mechanism alters the Spotify executable, which would invalidate that verification. On a native Debian or Ubuntu installation, `manage-spotify.py status`, `lock --consent` and `unlock --consent` report and change the package-specific hold. Holding Spotify delays its security updates. APT updates to other packages remain enabled. A user or administrator's hold is reported independently of a hold created by SpotLabs. The Spotify manager also supports exact approved native APT versions via `install`, `rollback` and `recover`; v26.12.8 currently has only a Linux desktop preview. [Debian apt-mark manual](https://manpages.debian.org/unstable/apt/apt-mark.8.en.html) · [Spicetify Windows lock implementation](https://github.com/spicetify/cli/blob/v2.46.7/src/cmd/block-updates.go)

## Signed SpotLabs updates

Build packages with `-UpdatePublicKey` to embed the publisher's Base64-encoded 32-byte Ed25519 public key. The publisher signs the exact `release-manifest.json` bytes and encodes the 64-byte signature in Base64 in `release-manifest.sig`. For GitHub distribution, both files need architecture suffixes, such as `release-manifest-windows-x64.json` and `release-manifest-windows-x64.sig`. Linux uses `linux-x64`. Rename these byte-for-byte. Local release directory fixtures use the generic names. Keep the publishing private key out of the repository and packages.

The installer verifies the signed manifest against the installed key, source revision, architecture, exact Spotify compatibility, size and SHA-256. Close Spotify and finish or pause active downloads before installing on Windows. Stop the Linux backend or user service and close the private Spotify desktop before updating. Local acceptance bundles have no publisher key, so production updates will require a trusted build provisioned by the publisher.

```powershell
./packaging/Update-SpotLabs.ps1 Check
./packaging/Update-SpotLabs.ps1 Install -Version v26.12.8 -Consent
./packaging/Update-SpotLabs.ps1 History
./packaging/Update-SpotLabs.ps1 Recover -Consent
./packaging/Update-SpotLabs.ps1 Rollback -Consent
```

```sh
app="${XDG_DATA_HOME:-$HOME/.local/share}/spotlabs"
python3 -I -B "$app/current/update-spotlabs.py" check --version v26.12.8
python3 -I -B "$app/current/update-spotlabs.py" install --version v26.12.8 --consent
python3 -I -B "$app/current/update-spotlabs.py" history
python3 -I -B "$app/current/update-spotlabs.py" recover --consent
python3 -I -B "$app/current/update-spotlabs.py" rollback --consent
```

`-LocalRelease` on Windows or `--local-release` on Linux accepts a local directory with the package and its signed manifest. Use `Recover` after an interrupted transaction, or `Rollback` to restore the preceding build. Windows records update history under `%LOCALAPPDATA%\SpotifyLocalHiFi\updates`. Linux records history and temporary staging under `${XDG_STATE_HOME:-$HOME/.local/state}/spotlabs`. Reattach the private Linux Spotify desktop if its launcher reports a version or backend-port change.
