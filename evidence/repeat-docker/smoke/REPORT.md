# TaskForge run `smoke`

Base commit: `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`  
Accepted tasks: 2; candidates attempted: 2; LLM calls: 6; LLM cost (list price): $1.0
Harbor matrix (1 attempt(s) per agent): ALL PASS

## Tasks
| task | axis | change | F2P | P2P | mutation score | spec review | difficulty (weak / strong probe) | Harbor nop | Harbor oracle |
|---|---|---|---|---|---|---|---|---|---|
| click-categorised-command-listings-in | presentation | new-feature | 23 | 2439 | 23/24 (0.958) | pass | - | [0.0] | [1.0] |
| click-ipaddress-parameter-type-with | value-types | new-feature | 39 | 2434 | 22/24 (0.917) | pass | - | [0.0] | [1.0] |

## All candidates
| candidate | status | reason |
|---|---|---|
| click-categorised-command-listings-in | accepted |  |
| click-ipaddress-parameter-type-with | accepted |  |

## Variation
Distinct axes: 2/2; distinct primary modules: 2/2

| metric (pairwise, lower = more different) | mean | max |
|---|---|---|
| instruction_cosine | 0.197 | 0.197 |
| file_jaccard | 0.0 | 0.0 |
| function_jaccard | 0.0 | 0.0 |
| test_api_jaccard | 0.083 | 0.083 |
