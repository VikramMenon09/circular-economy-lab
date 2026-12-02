# Historical report fixtures

These three files were captured from Circular Economy Lab **0.4.0**, commit `b33000daf586b11f59572cceed6ecfabb7eb407e`, before changing the release version or implementing verification. They use only the project's original, explicitly hypothetical examples. No observed factors or external datasets are included.

| File | Original command arguments after `python3 -m circular_economy_lab` | SHA-256 |
| --- | --- | --- |
| `comparison.json` | `compare examples/hypothetical-packaging.json` | `4288747d38f9793c94d74f6b130b9c918cc10775251370d6d6269b2d2917b177` |
| `wash.json` | `wash-sensitivity examples/hypothetical-packaging.json examples/hypothetical-wash-grid.json` | `c90849474d7cb23769aea4dd5959b70ea349adc8c1e464217e1c17645c797b26` |
| `demand.json` | `demand-sensitivity examples/hypothetical-demand-packaging.json examples/hypothetical-demand-grid.json` | `09db2101c3d7179d47d0e30f5720570d8793997eb3cc09ebf5a7fc6d84ac527e` |

The snapshots contain deterministic output from the unchanged 0.4.0 builders and encoders, using Python 3.15 on macOS. The normal CLI's output matches those bytes. Each report includes its original source text, source SHA-256 and declared tool version. Their exact bytes and embedded source identities are pinned in `tests/test_verification_history.py`, and CI also verifies these files through the installed command.

Keep these historical fixtures unchanged. Do not regenerate them with current builders, change their version labels, or update their pinned hashes to conceal a compatibility failure. If a new model/report contract intentionally drops an older version, change the explicit compatibility policy and documentation instead. New supported producer versions need separately captured fixtures from their own revision.
