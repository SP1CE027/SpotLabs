# Music Downloader

Double-click **Music Downloader.cmd**, paste a YouTube Music or YouTube playlist link at the first prompt, and press Enter. Use this downloader for media you are authorized to download. It uses the YouTube Music account signed in to your existing Firefox profile. Option **09** checks whether YouTube accepts the Firefox session.

Completed audio appears under the sibling **saves** folder. Each playlist gets its own directory. A playlist retains its assigned directory if its title changes. Reopen a playlist to pick up where you left off or to fetch newly added tracks. Local tracks are retained when an online playlist changes.

## Menu shortcuts

| Option | Action |
| --- | --- |
| 02 | Queue several playlist URLs. Submit a blank line to start. |
| 03 | Resume the saved queue or a tracked playlist. |
| 04 | Retry tracks recorded as failed. |
| 05 | Refresh the catalog for tracked playlists and download new or missing tracks. |
| 06 | Check verified tracks for a meaningful improvement in available source quality. |
| 07 | Verify tracked audio and queue affected tracks for repair. Enter **R** here to repair missing artwork using the existing audio. |
| 08 | Open playlist and timestamped session logs. |
| 09 | Test Firefox authentication. |
| 10 | Check for official executable updates. **Update.cmd** runs the same maintenance operation. |
| 11 | Display dependency versions and free disk space. |
| 12 | Open settings or reset automatic Firefox profile selection. |

## Audio and recovery

The downloader prefers non-DRC versions of the original audio track, ranks by source bitrate, and favors Opus when the bitrates match. Opus is stream-copied to Ogg Opus and AAC to M4A. Each new file passes FFprobe before it moves into the library. Artwork issues are recorded in the quality log and can be repaired through option **07**.

Each yt-dlp process reads Firefox cookies directly through yt-dlp. Dispatch pauses at every 100 tracks or when the current coordination window reaches 20 minutes. Existing transfers can finish before dispatch resumes with fresh cookie reads. If YouTube asks you to sign in again, renew your session in Firefox and use option **03**. A terminated session retains committed files and resumable partial downloads.

The terminal and session reports show actual transfer progress and quality information where available. See **logs** for session results and per-track quality, **state** for the local SQLite library and queue, and **tests** for the isolated acceptance-test results. The update utility preserves the previous working executable versions and restores them if validation fails.

## Move tracking into SpotLabs

In SpotLabs, open **Downloads → Import standalone downloader tracking**. Both downloaders must use the standalone downloader's sibling `saves` directory. Close the standalone downloader, enter the full path to its `state/library.sqlite3`, and confirm. SpotLabs backs up its download database before adding records for verified files that remain in place. Your original database, music, queue, download history, and browser settings are left intact. Existing SpotLabs records take precedence.
