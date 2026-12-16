---
name: vlog-cut
description: Edit local footage and music into a story-driven YouTube vlog with beat-synced cuts, a tracked perspective music player, chapter cards, restrained transitions, bilingual subtitles, thumbnails and export checks. Use for a new edit or a revision. 适用于“用视频和配乐剪一期 Vlog”“按鼓点和高潮卡点”“按拍摄时间重剪”“加随镜头移动的音乐播放器”等任务。
---

# Vlog Cut

Deliver a finished video when the user asks for an edit. Follow their brief, language, location, length, music choices and style references. Do not publish the video or send media to external services without authorization.

## Review the footage and the music

1. Resolve `scripts/vlog.py` relative to this skill. Use Python with the packages in `requirements.txt`. Run `python scripts/vlog.py doctor` when setting up a machine. See the [installation instructions](README.md) for virtual environments, fonts and FFmpeg.
2. Use the files or folders supplied in this request. Otherwise check `VLOG_INBOX`, then `VlogInbox` in the user's project. Separate episodes, references, earlier renders and raw clips. Create a fresh output directory outside the source folder. Keep the originals and earlier releases.
3. Run `python scripts/vlog.py prepare <inputs...> --out <project>`. Read `media.json`, including skipped files, and inspect all contact sheets in `work/review/`. Seek more closely around candidate shots, expressions and actions. Listen to the start, candidate drops and quieter sections of each song. Use `python scripts/vlog.py listen <project> M01 20 8` for an eight-second excerpt at source second 20. The same command accepts a video ID or `final`.
4. Confirm the sequence of events using footage, sound and capture times. Distinguish uncertain timestamps, gaps and time zones. Ask only about facts that materially affect the story and cannot be omitted or established from the footage.

## Make the cut

Read the [editing guide](references/editing.md) and [timeline reference](references/sequence.md). The automatic assembly is a starting point based on sampling and image clarity. Replace it with editorial choices in `story.json`.

- Build toward a question, reveal or change. Use the strongest moment to motivate a brief preview, then establish the day, vary the pace and close with a visual callback. Adjust the structure for short clips.
- Assign songs by mood, listen to the actual accents, then lock key actions to the beat. Preserve a few uninterrupted ambient moments. Use voice bridges to carry dialogue or location sound over picture changes. Avoid cutting through a spoken line.
- Open directly on the footage. If location sound leads the story, let it play until the first music cue. Start each new track over a stable, uninterrupted shot with 4–6 seconds of usable space. Overlay the perspective player from the first music frame. Keep the music in point, duration and beat grid intact. Reuse a song without another overlay unless requested.
- Review the opening shot of each track. Place the trapezoid on a visible surface with its far edge narrower, set the anchor to a stable feature, and keep titles and faces clear. Use a foreground polygon when an object should hide part of the player. Check the album art, text, progress and movement in the render. For older projects, check for missing title and artist tags and supply them on the music row. Recheck absolute timestamps after changes.
- Use light bilingual type, photo chapter cards, hard cuts and a few motivated wipes or split panels. Use the episode's own stills. Write concise, grounded captions and translations, real chapter names, cover copy, a title, a short description and track credits. Do not invent dialogue or personal details.
- Run `python scripts/vlog.py plan <project>`. Check `timeline.json` for timing, song positions, player start frames, warnings and missing tracks. Correct issues in `story.json`. For revisions, copy media.json and story.json into a new output folder before editing.

## Render and verify

Run `python scripts/vlog.py render <project>` and wait for completion. Use `--cpu --jobs 2` for a CPU fallback. Review both covers, `work/QC-*.jpg`, `work/check.log` and audio around major cuts. Investigate black frames, unintended freezes, long silences, clipping, unreadable type, exposed personal information and privacy-sensitive shots. Recut and render again as needed. Use `check <project>` to repeat the decode check.

Link the final video, preview, covers, two subtitle files and YouTube copy. Report runtime, any omitted inputs, assumptions and unverified rights. Retain the editable project locally.
