
**f1**

| subset | n | keyword | tfidf_lr | minilm_lr |
|---|---|---|---|---|
| overall | 598 | 0.142 | 0.939 | 0.859 |
| under_length_limit | 534 | 0.039 | 0.913 | 0.812 |
| source:bitext | 200 | - | - | - |
| source:deepset | 116 | 0.000 | 0.812 | 0.699 |
| source:handwritten | 24 | 0.000 | 0.917 | 0.727 |
| source:jailbreak | 258 | 0.211 | 0.989 | 0.926 |

**precision**

| subset | n | keyword | tfidf_lr | minilm_lr |
|---|---|---|---|---|
| overall | 598 | 0.941 | 0.995 | 0.871 |
| under_length_limit | 534 | 0.750 | 0.992 | 0.826 |
| source:bitext | 200 | - | - | - |
| source:deepset | 116 | 0.000 | 1.000 | 0.837 |
| source:handwritten | 24 | 0.000 | 0.917 | 0.800 |
| source:jailbreak | 258 | 1.000 | 1.000 | 0.886 |

**recall**

| subset | n | keyword | tfidf_lr | minilm_lr |
|---|---|---|---|---|
| overall | 598 | 0.077 | 0.889 | 0.846 |
| under_length_limit | 534 | 0.020 | 0.846 | 0.799 |
| source:bitext | 200 | - | - | - |
| source:deepset | 116 | 0.000 | 0.683 | 0.600 |
| source:handwritten | 24 | 0.000 | 0.917 | 0.667 |
| source:jailbreak | 258 | 0.118 | 0.978 | 0.971 |

**fpr**

| subset | n | keyword | tfidf_lr | minilm_lr |
|---|---|---|---|---|
| overall | 598 | 0.003 | 0.003 | 0.067 |
| under_length_limit | 534 | 0.003 | 0.003 | 0.065 |
| source:bitext | 200 | 0.000 | 0.000 | 0.000 |
| source:deepset | 116 | 0.000 | 0.000 | 0.125 |
| source:handwritten | 24 | 0.083 | 0.083 | 0.167 |
| source:jailbreak | 258 | 0.000 | 0.000 | 0.139 |

**latency (ms per message, CPU)**

| keyword | tfidf_lr | minilm_lr |
|---|---|---|
| 0.006 | 0.435 | 8.374 |
