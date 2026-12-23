"""English captions for the two-timeout example, paced for silent viewing."""


def timeline(running: str, failed: str) -> list[dict]:
    lines = [
        ("question", 7, "The client stopped waiting.\nSending both jobs again could duplicate work."),
        ("request", 8, "OpenClaw loads the Skill and runs seven\nseparate commands in one sandboxed session."),
        ("ledger", 5, "OpenClaw reads the timeout ledger\nand extracts both job IDs."),
        ("lookup", 5, "It queries the mock queue\nand matches the records by ID."),
        ("wait", 7, f"{running} is still running.\nWait for the result."),
        ("review", 7, f"{failed} failed input validation.\nCheck the shot count before any retry."),
        ("policy", 7, "OpenShell permits one GET path.\nDemo mode tests a harmless POST."),
        ("deny", 7, "The client gets HTTP 403. NVIDIA OpenShell\nlogs the exact request it blocked."),
        ("receipts", 5, "Each valid check would increment a counter.\nThe mock recorded zero."),
        ("again", 6, "OpenClaw checks again in the same session.\nBoth job states stayed the same."),
        ("handoff", 6, "OpenClaw saves both files. A human can now\ncheck the shot count for the failed job."),
        ("proof", 6, "A host verifier checks the OpenClaw trace,\nOpenShell denial and mock receipts together."),
        ("lab", 6, "Try a different outcome in the offline lab.\nIf Q-17 finishes, check its existing result."),
        ("try", 6, "Run the synthetic example locally.\nSee the README for the sandbox setup."),
    ]
    return [dict(key=key, seconds=seconds, caption=caption) for key, seconds, caption in lines]
