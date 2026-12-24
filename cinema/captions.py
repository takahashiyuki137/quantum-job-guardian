"""English descriptive captions with reviewed positions for the mechanical desk."""

from pathlib import Path
import sys

# In, out, vertical placement, center explicitly, description.
CUES = [
    (0.120, 3.270,  2, True , 'Two synthetic quantum jobs time out.'),
    (3.420, 6.060, 70, True , '[Two clicks] Q-17. Q-42.'),
    (6.320, 8.890, 19, True , 'Would you submit them again?'),
    (9.040, 11.320, 72, True , 'The client stopped waiting.'),
    (12.180, 14.670,  1, True , 'Q-17 is running. Q-42 failed.'),
    (14.790, 16.920,  1, True , 'A retry could run Q-17 twice.'),
    (18.080, 22.590, 70, True , 'One request. OpenClaw runs seven commands.'),
    (22.750, 25.720, 73, True , 'OpenClaw finds both job IDs in the ledger.'),
    (25.830, 28.100, 73, True , 'The queue replies in reverse order.'),
    (28.230, 30.910, 73, True , 'The tool matches the jobs by ID.'),
    (31.030, 33.960, 19, True , 'NVIDIA OpenShell allows GET on one path.'),
    (34.120, 38.330, 19, True , 'This test can only add 1 to a counter.'),
    (38.460, 40.320, 19, True , '[Clunk] POST blocked. HTTP 403.'),
    (40.430, 42.220, 19, True , 'The same session continues.'),
    (42.310, 44.890, 19, True , 'The next GET passes through.'),
    (45.080, 47.880,  1, True , 'The log shows a layer-7 denial for Q-42.'),
    (48.010, 49.950,  1, False, 'The recheck found no change.'),
    (50.060, 53.250, 25, True , 'Both runs recorded zero POSTs at the mock.'),
    (53.710, 56.050,  1, True , 'Both start with a queue read.'),
    (56.150, 59.090,  1, False, 'The agent on the left skipped the test.'),
    (59.140, 62.170,  1, False, '[Impact] OpenShell blocked the test POST.'),
    (62.450, 65.130, 61, True , 'OpenClaw read the queue again.'),
    (65.240, 67.950,  1, False, 'Only that run saved both handoff files.'),
    (68.120, 70.680, 73, True , 'Wait for Q-17. Review Q-42.'),
    (70.800, 73.470, 73, True , 'Q-42 had an invalid repeat count (shots).'),
    (73.550, 75.870,  1, False, 'A person decides whether to retry.'),
    (76.030, 79.630,  1, True , 'The host checks all three records.'),
    (79.720, 81.960,  1, False, 'The policy and both files pass too.'),
    (82.030, 84.690,  1, True , '15 separate read-only investigations.'),
    (84.790, 87.030,  1, True , '[Clicks] OpenClaw ran 87 commands.'),
    (87.170, 89.190,  1, True , '12 rechecks found 3 jobs complete.'),
    (89.200, 91.990,  1, True , '15 handoffs passed. A Python script was faster.'),
    (92.120, 95.230,  1, False, 'Wait for Q-17. Review Q-42.'),
    (95.370, 98.730,  1, False, 'Let AI investigate.\nKeep humans in control.'),
]


def stamp(t):
    a = round(t * 1000)
    return f"00:{a // 60000:02d}:{a // 1000 % 60:02d}.{a % 1000:03d}"


def create(filename):
    out = ["WEBVTT", ""]
    end = 0
    for i, (a, b, y, centered, msg) in enumerate(CUES):
        if not (end <= a < b <= 99 and 0 <= y <= 90 and 1 <= len(msg.splitlines()) <= 2):
            raise ValueError((i, msg))
        end = b
        placement = f" line:{y}%"
        if centered:
            placement += " position:50% align:center"
        out.extend([stamp(a) + " --> " + stamp(b) + placement, msg, ""])
    filename.write_bytes("\n".join(out).encode("utf-8"))


if __name__ == "__main__":
    create(Path(sys.argv[1]))
