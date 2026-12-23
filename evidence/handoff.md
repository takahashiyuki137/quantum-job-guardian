# Quantum Job Guardian | Synthetic handoff

Run **b5a1b18a4010**. A person must decide on any retry.

| Job | Queue state | Action | Evidence and next step | Change |
| --- | --- | --- | --- | --- |
| Q-17 | RUNNING | WAIT | Still running. Wait for the result. | - |
| Q-42 | FAILED | REVIEW | Invalid shot count. Check the shots field before any retry. | - |
