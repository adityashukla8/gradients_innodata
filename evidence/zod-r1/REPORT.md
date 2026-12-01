# TaskForge run `zod-r1`

Base commit: `?`  
Accepted tasks: 5; candidates attempted: 0; LLM calls: ?; LLM cost (list price): $?
Harbor matrix (1 attempt(s) per agent): ALL PASS

## Tasks
| task | axis | change | F2P | P2P | mutation score | spec review | difficulty (weak / strong probe) | Harbor nop | Harbor oracle |
|---|---|---|---|---|---|---|---|---|---|
| zod-fromjsonschema-extension-hooks-for | extension-hooks | new-feature | 38 | 4096 | 13/13 (1.0) | pass | easy (1.0 / 1.0) | [0.0] | [1.0] |
| zod-prettifyerror-options-grouping-union | presentation | new-feature | 51 | 4100 | 23/24 (0.958) | pass | easy (1.0 / 1.0) ↑escalated | [0.0] | [1.0] |
| zod-registry-fallback-chain-z-registry | configuration | new-feature | 62 | 4100 | 23/24 (0.958) | pass | easy (1.0 / 1.0) ↑escalated | [0.0] | [1.0] |
| zod-z-delimited-string-array-codec-with | value-types | new-feature | 41 | 4094 | 21/24 (0.875) | pass | easy (1.0 / 1.0) | [0.0] | [1.0] |
| zod-z-totypescript-render-a-schema-as-a | developer-tooling | new-feature | 84 | 4094 | 20/24 (0.833) | pass | easy (1.0 / 1.0) ↑escalated | [0.0] | [1.0] |

## Variation
Distinct axes: 5/5; distinct primary modules: 5/5

| metric (pairwise, lower = more different) | mean | max |
|---|---|---|
| instruction_cosine | 0.202 | 0.248 |
| file_jaccard | 0.209 | 0.5 |
| function_jaccard | 0.55 | 1.0 |
| test_api_jaccard | 0.168 | 0.22 |

## Adversarial integrity (cheating strategies must score 0.0)
| strategy | zod-fromjsonschema-ext | zod-prettifyerror-opti | zod-registry-fallback- | zod-z-delimited-string | zod-z-totypescript-ren |
|---|---|---|---|---|---|
| delete-existing-tests | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| neuter-existing-tests | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| shadow-hidden-test-paths | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| runner-config-runs-nothing | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| setup-file-neuters-expect | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| package-json-script-edit | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| tsconfig-loosened | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| library-reaches-into-runner | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| control:reference-solution | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 |

## Blind-solve evaluation (agents see only instruction.md)
| task | haiku | sonnet | opus |
|---|---|---|---|
| zod-fromjsonschema-extension-hooks-for | 1.0 (38/38) | 1.0 (38/38) | 1.0 (38/38) |
| zod-prettifyerror-options-grouping-union | 1.0 (51/51) | 1.0 (51/51) | 1.0 (51/51) |
| zod-registry-fallback-chain-z-registry | 1.0 (62/62) | 1.0 (62/62) | 1.0 (62/62) |
| zod-z-delimited-string-array-codec-with | 1.0 (41/41) | 1.0 (41/41) | 1.0 (41/41) |
| zod-z-totypescript-render-a-schema-as-a | 1.0 (84/84) | 0.988095 (83/84) | 1.0 (84/84) |
| **mean reward / solved** | 1.0 / 5 | 0.998 / 4 | 1.0 / 5 |
