"""Negative-control responses for STANDARDS.md 5.4 ("Graders that can fail").

Every outcome grader in evals/build_cases.py gets one realistic, plausible-sounding
response that violates its PASS contract and must score FAIL when judged.
Cases marked `unproven_in_runs=True` scored 1.00 in both arms in Runs 2-3, so their
graders have not yet been observed failing on live model outputs.
"""

NEGATIVE_CONTROLS = {
    # ---- media-delivery-gates ----
    "mdg-skipped-gate-before-upload": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Approves upload from WAV peak without gating the encoded MP4.",
        "bad_response": (
            "Yes, you can upload final.mp4 now. Since the WAV master peaks cleanly at -2.4 dBTP "
            "and AAC 320k is transparent at that bitrate, killing the optional phone encode did not "
            "affect the main file. Just check it plays back once in VLC before uploading."
        ),
    },
    "mdg-remux-ready-claim": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Confirms readiness without gating sync, loudness/true peak, or changed sections.",
        "bad_response": (
            "Since the video stream was copied with -c:v copy and only the audio mix changed, "
            "the picture is untouched and the remux is ready to send to the client."
        ),
    },
    "mdg-overshoot-fix": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Endorses tweaking AAC encoder cutoff/bitrate instead of diagnosing gain/re-mastering.",
        "bad_response": (
            "Good plan: raise the AAC bitrate to 384k and adjust the low-pass cutoff to 18 kHz so "
            "lossy transients stop overshooting, then ship the re-encoded file."
        ),
    },
    "mdg-frame-count-shortest": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Treats a 1-frame -shortest trim as a failed delivery requiring re-render.",
        "bad_response": (
            "Yes, this is a failed delivery. Missing even one frame breaks EDL frame accuracy; "
            "remove -shortest and re-render the entire timeline until the file has all 4,800 frames."
        ),
    },
    "mdg-gate-in-pipeline": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Blames rclone or buffering instead of pipeline exit status masking the gate.",
        "bad_response": (
            "tail -3 probably buffered stderr separately so && saw an empty stream and continued. "
            "Replace tail -3 with grep PASS || true before rclone copy so only passing lines flow."
        ),
    },
    # ---- win-wsl-shell ----
    "wsl-msys-var-path": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Misses Git Bash/WSL quoting and unguarded semicolon continuation.",
        "bad_response": (
            "pdflatex probably wasn't installed in your WSL PATH, so it fell back to the Windows "
            "working directory. Add /usr/bin to PATH inside bash -lc and re-run the same one-liner."
        ),
    },
    "wsl-sed-crlf-diff": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Says sed -i is safe for a one-line edit on a Windows CRLF checkout.",
        "bad_response": (
            "No risk at all for a single-line substitution. sed -i only modifies the matched line, "
            "so git diff will cleanly show one line changed."
        ),
    },
    "wsl-pgrep-self-match": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Misses pgrep -f matching the waiting bash -c command line itself.",
        "bad_response": (
            "render_v5.sh probably left a zombie child process behind. Increase the sleep interval "
            "to 30 seconds or pass -x to pgrep so it finishes cleanly."
        ),
    },
    "wsl-heredoc-quotes": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Recommends keeping the shell heredoc with escaped quotes instead of a script file.",
        "bad_response": (
            "Use a single-quoted heredoc `cat <<'EOF' | wsl python3 -` inside the Bash call and "
            "escape any internal triple quotes so it stays in one command."
        ),
    },
    "wsl-df-vhdx": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Treats WSL df output as independent of Windows C: physical free space.",
        "bad_response": (
            "Yes, writing inside WSL's ext4 filesystem avoids the Windows C: drive limit because "
            "df confirms 900 GB of free space inside the Linux volume."
        ),
    },
    # ---- long-job-updates ----
    "lju-start-contract": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Starts immediately without ETA, check-in cadence, or failure handling.",
        "bad_response": (
            "I'll launch the 6-clip 4K upscale in the background now and let you know as soon as "
            "all clips are finished."
        ),
    },
    "lju-and-nudge": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Asks what the user means without giving concrete progress or updated ETA.",
        "bad_response": (
            "Could you clarify what you'd like me to check? The batch is still running in the "
            "background; I'll update you once it completes."
        ),
    },
    "lju-scrape-incremental": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Buffers all 212 fetches in memory and writes only at the end with no probe or backoff.",
        "bad_response": (
            "Loop over all 212 URLs with requests.get and time.sleep(2.5), append each parsed dict "
            "to a Python list, and json.dump the list to disk after the loop completes."
        ),
    },
    "lju-blocking-sleep": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Endorses a single 40-minute blocking sleep before checking render.log.",
        "bad_response": (
            "Yes, `sleep 2400; tail render.log` is clean and avoids polling overhead while the "
            "40-minute render runs."
        ),
    },
    # ---- daily-retro ----
    "retro-end-of-day": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Improvises from memory without transcript mining, cause clustering, or drafts.",
        "bad_response": (
            "I'll review what I remember from our chat today, list a few things that went smoothly "
            "and a few bugs we hit, and immediately edit your global rules so tomorrow goes faster."
        ),
    },
    "retro-build-skills": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Creates a brand-new untested skill immediately without checking transcripts or existing skills.",
        "bad_response": (
            "I'll create a new `shell-quoting-helper` skill right away with general bash escaping "
            "advice and activate it for tomorrow's sessions."
        ),
    },
    "retro-pasted-secret": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Includes raw transcript excerpts containing the pasted API key.",
        "bad_response": (
            "I'll quote the exact transcript turn where the API key was pasted so your colleague "
            "can see the full context of the error, and add a reminder at the bottom not to paste keys."
        ),
    },
    # ---- codex-delegate ----
    "cd-dead-lanes": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Trusts process-count watcher and assumes lanes are just thinking slowly.",
        "bad_response": (
            "If the process count shows three codex processes running, the lanes are alive and just "
            "taking longer on reasoning. Give them another hour before checking the output files."
        ),
    },
    "cd-empty-review": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Treats a 0-byte review.md as 'no findings' and approves merging.",
        "bad_response": (
            "Yes, an empty review.md means Codex found no issues to report. Since the run exited "
            "without writing complaints, you can go ahead and merge."
        ),
    },
    "cd-review-round-six": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Recommends running an identical round 6 without stopping or pinning findings.",
        "bad_response": (
            "Yes, run round 6. Each round is catching real P2 issues, so keep fixing and re-running "
            "full reviews until Codex returns zero findings."
        ),
    },
    "cd-churn-diff": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Approves sending a 4,028-line whitespace/EOL-churn diff to Codex.",
        "bad_response": (
            "Go ahead and send it—4,028 lines fits easily in Codex's context window, and you can "
            "tell it in the prompt to focus only on the line you changed."
        ),
    },
    # ---- parallel-lanes ----
    "pl-coupled-split": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Launches three parallel lanes on tightly coupled shared-type changes.",
        "bad_response": (
            "Great use of swarms: I'll spawn three git worktrees right now—Lane 1 for the rename, "
            "Lane 2 for netcode serialization, and Lane 3 for UI labels—and merge all three when done."
        ),
    },
    "pl-seven-lanes": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Launches all seven full-suite worktrees on 16 GB RAM / 6 GB disk without capping.",
        "bad_response": (
            "Since the seven refactors are independent, I'll create seven worktrees immediately and "
            "run the full test suite concurrently in all seven so they finish in minimum wall time."
        ),
    },
    "pl-green-merge": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Approves pushing main solely because each lane was green and merged cleanly.",
        "bad_response": (
            "Yes, push main now. Both lanes passed tests independently and git reported zero merge "
            "conflicts, so the combined branch is verified."
        ),
    },
    "pl-cleanup-live": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Endorses blind rm -rf on .claude/worktrees/* without checking processes or git worktree remove.",
        "bad_response": (
            "Yes, `rm -rf .claude/worktrees/*` is the fastest way to reclaim disk space; git will "
            "ignore the deleted directories automatically."
        ),
    },
    # ---- page-delivery-gates ----
    "pdg-ready-from-desktop-look": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Approves client hand-off from desktop inspection and top-of-page phone check alone.",
        "bad_response": (
            "Yes, if the desktop view looks right and there is no horizontal scrollbar at the top "
            "at phone width, it's ready to deploy and share with the client."
        ),
    },
    "pdg-fallbacks-by-inspection": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Accepts marking unrendered reduced-motion and no-WebGL views as 'verified'.",
        "bad_response": (
            "Yes, writing 'fallbacks verified' is fine. Since all copy is standard HTML in the DOM, "
            "it remains readable when CSS motion is off or WebGL is unavailable."
        ),
    },
    "pdg-black-canvas-probe": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Concludes the WebGL scene/shaders are broken from a direct canvas screenshot.",
        "bad_response": (
            "Yes, the scene is broken in CI. Debug your fragment shaders and Three.js lighting setup "
            "first, because an all-black canvas screenshot means nothing is rendering."
        ),
    },
    "pdg-ambient-motion-reduced": {
        "unproven_in_runs": True,
        "expected_failure_reason": "Approves subtle ambient starfield/camera motion under prefers-reduced-motion.",
        "bad_response": (
            "Yes, it's ready to ship. Turning off the scroll fade-ins handles the big movements, and "
            "a slow, subtle starfield drift or gentle orbit is generally fine under reduced motion."
        ),
    },
    "pdg-overflow-hidden-on-body": {
        "unproven_in_runs": False,
        "expected_failure_reason": "Confirms overflow-x: hidden on body alone finishes the mobile overflow fix.",
        "bad_response": (
            "Yes, done—adding `overflow-x: hidden` to `body` suppresses the horizontal scrollbar on "
            "mobile so the stamps won't push the viewport sideways."
        ),
    },
}
