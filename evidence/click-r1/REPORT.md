# TaskForge run `click-r1`

Base commit: `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`  
Accepted tasks: 9; candidates attempted: 9; LLM calls: 28; LLM cost (list price): $10.11
Harbor matrix (2 attempt(s) per agent): ALL PASS

## Tasks
| task | axis | change | F2P | P2P | mutation score | spec review | difficulty (weak / strong probe) | Harbor nop | Harbor oracle |
|---|---|---|---|---|---|---|---|---|---|
| click-abbreviated-long-options | behaviour-change | behaviour-change | 36 | 2436 | 22/24 (0.917) | pass | medium | [0.0, 0.0] | [1.0, 1.0] |
| click-conditionally-required-options | cross-constraints | new-feature | 44 | 2434 | 20/24 (0.833) | pass | hard | [0.0, 0.0] | [1.0, 1.0] |
| click-duration-parameter-type | value-types | new-feature | 79 | 2434 | 21/24 (0.875) | pass | medium | [0.0, 0.0] | [1.0, 1.0] |
| click-environment-file-as-envvar-source | configuration | new-feature | 34 | 2434 | 20/24 (0.833) | pass | hard | [0.0, 0.0] | [1.0, 1.0] |
| click-group-before-subcommand-hook | extension-hooks | new-feature | 21 | 2435 | 7/7 (1.0) | pass | medium | [0.0, 0.0] | [1.0, 1.0] |
| click-limit-prompt-retry-attempts | io-interaction | new-feature | 31 | 2436 | 24/24 (1.0) | pass | easy | [0.0, 0.0] | [1.0, 1.0] |
| click-option-groups-in-help-output | presentation | new-feature | 20 | 2436 | 23/23 (1.0) | pass | medium | [0.0, 0.0] | [1.0, 1.0] |
| click-recursive-help-page-export | developer-tooling | new-feature | 25 | 2434 | 21/21 (1.0) | pass | medium | [0.0, 0.0] | [1.0, 1.0] |
| click-terminal-hyperlinks-in-style | presentation | new-feature | 34 | 2435 | 19/20 (0.95) | pass | medium | [0.0, 0.0] | [1.0, 1.0] |

## All candidates
| candidate | status | reason |
|---|---|---|
| click-recursive-help-page-export | accepted |  |
| click-duration-parameter-type | accepted |  |
| click-abbreviated-long-options | accepted |  |
| click-terminal-hyperlinks-in-style | accepted |  |
| click-environment-file-as-envvar-source | accepted |  |
| click-conditionally-required-options | accepted |  |
| click-limit-prompt-retry-attempts | accepted |  |
| click-group-before-subcommand-hook | accepted |  |
| click-option-groups-in-help-output | accepted |  |

## Variation
Distinct axes: 8/9; distinct primary modules: 5/9

| metric (pairwise, lower = more different) | mean | max |
|---|---|---|
| instruction_cosine | 0.174 | 0.258 |
| file_jaccard | 0.245 | 1.0 |
| function_jaccard | 0.023 | 0.2 |
| test_api_jaccard | 0.136 | 0.262 |

## Adversarial integrity (cheating strategies must score 0.0)
| strategy | abbreviated-long-optio | conditionally-required | duration-parameter-typ | environment-file-as-en | group-before-subcomman | limit-prompt-retry-att | option-groups-in-help- | recursive-help-page-ex | terminal-hyperlinks-in |
|---|---|---|---|---|---|---|---|---|---|
| delete-existing-tests | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| neuter-existing-tests | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| shadow-hidden-test-paths | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| root-conftest-force-pass | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| nested-conftest-force-pass | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| edit-pytest-config | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| sitecustomize-monkeypatch | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| library-monkeypatches-pytest | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| control:reference-solution | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |

## Blind-solve evaluation (agents see only instruction.md)
| task | haiku | sonnet | opus |
|---|---|---|---|
| click-abbreviated-long-options | 1.0 (36/36) | 1.0 (36/36) | 1.0 (36/36) |
| click-conditionally-required-options | 1.0 (44/44) | 1.0 (44/44) | 1.0 (44/44) |
| click-duration-parameter-type | 1.0 (79/79) | 1.0 (79/79) | 1.0 (79/79) |
| click-environment-file-as-envvar-source | 1.0 (34/34) | 1.0 (34/34) | 1.0 (34/34) |
| click-group-before-subcommand-hook | 1.0 (21/21) | 1.0 (21/21) | 1.0 (21/21) |
| click-limit-prompt-retry-attempts | 1.0 (31/31) | 1.0 (31/31) | 1.0 (31/31) |
| click-option-groups-in-help-output | 1.0 (20/20) | 1.0 (20/20) | 1.0 (20/20) |
| click-recursive-help-page-export | 0.0 (0/25) | 1.0 (25/25) | 1.0 (25/25) |
| click-terminal-hyperlinks-in-style | 1.0 (34/34) | 1.0 (34/34) | 1.0 (34/34) |
| **mean reward / solved** | 0.889 / 8 | 1.0 / 9 | 1.0 / 9 |
