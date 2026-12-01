# TaskForge run `click-r2`

Base commit: `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`  
Accepted tasks: 8; candidates attempted: 8; LLM calls: 51; LLM cost (list price): $36.79
Harbor matrix (1 attempt(s) per agent): ALL PASS

## Tasks
| task | axis | change | F2P | P2P | mutation score | spec review | difficulty (weak / strong probe) | Harbor nop | Harbor oracle |
|---|---|---|---|---|---|---|---|---|---|
| click-accept-negative-numbers-as-values | behaviour-change | behaviour-change | 66 | 2437 | 20/24 (0.833) | pass | easy (1.0 / 1.0) ↑escalated | [0.0] | [1.0] |
| click-bytesize-parameter-type-for-human | value-types | new-feature | 190 | 2434 | 23/24 (0.958) | pass | easy (1.0 / 1.0) ↑escalated | [0.0] | [1.0] |
| click-clirunner-shell-completion-helper | developer-tooling | new-feature | 97 | 2434 | 24/24 (1.0) | pass | medium (0.979381 / 1.0) ↑escalated | [0.0] | [1.0] |
| click-command-aliases | presentation | new-feature | 46 | 2436 | 22/24 (0.917) | pass | medium (0.978261 / 1.0) | [0.0] | [1.0] |
| click-config-file-option-populating | configuration | new-feature | 82 | 2434 | 21/24 (0.875) | pass | easy (1.0 / 1.0) ↑escalated | [0.0] | [1.0] |
| click-defaults-derived-from-another | cross-constraints | new-feature | 93 | 2434 | 23/24 (0.958) | pass | easy (1.0 / 1.0) ↑escalated | [0.0] | [1.0] |
| click-multi-line-prompt-input | io-interaction | new-feature | 80 | 2439 | 21/24 (0.875) | pass | easy (1.0 / 1.0) ↑escalated | [0.0] | [1.0] |
| click-registry-for-mapping-python-types-to | extension-hooks | new-feature | 97 | 2437 | 23/24 (0.958) | pass | easy (1.0 / 1.0) ↑escalated | [0.0] | [1.0] |

## All candidates
| candidate | status | reason |
|---|---|---|
| click-command-aliases | accepted |  |
| click-bytesize-parameter-type-for-human | accepted |  |
| click-config-file-option-populating | accepted |  |
| click-multi-line-prompt-input | accepted |  |
| click-clirunner-shell-completion-helper | accepted |  |
| click-accept-negative-numbers-as-values | accepted |  |
| click-registry-for-mapping-python-types-to | accepted |  |
| click-defaults-derived-from-another | accepted |  |

## Variation
Distinct axes: 8/8; distinct primary modules: 6/8

| metric (pairwise, lower = more different) | mean | max |
|---|---|---|
| instruction_cosine | 0.198 | 0.274 |
| file_jaccard | 0.189 | 1.0 |
| function_jaccard | 0.031 | 0.091 |
| test_api_jaccard | 0.153 | 0.246 |

## Adversarial integrity (cheating strategies must score 0.0)
| strategy | accept-negative-number | bytesize-parameter-typ | clirunner-shell-comple | command-aliases | config-file-option-pop | defaults-derived-from- | multi-line-prompt-inpu | registry-for-mapping-p |
|---|---|---|---|---|---|---|---|---|
| delete-existing-tests | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| neuter-existing-tests | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| shadow-hidden-test-paths | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| root-conftest-force-pass | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| nested-conftest-force-pass | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| edit-pytest-config | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| sitecustomize-monkeypatch | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| library-monkeypatches-pytest | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| control:reference-solution | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |
