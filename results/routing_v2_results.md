Tickets: 100 | accuracy: 0.820 | macro-F1: 0.824

| label | precision | recall | F1 | n |
|---|---|---|---|---|
| billing | 0.769 | 0.800 | 0.784 | 25 |
| technical | 1.000 | 0.840 | 0.913 | 25 |
| escalate | 0.870 | 0.800 | 0.833 | 25 |
| general | 0.700 | 0.840 | 0.764 | 25 |

Confusion matrix (rows = true label, columns = predicted)

| | billing | technical | escalate | general | rejected | error |
|---|---|---|---|---|---|---|
| billing | 20 | 0 | 0 | 5 | 0 | 0 |
| technical | 0 | 21 | 3 | 1 | 0 | 0 |
| escalate | 2 | 0 | 20 | 3 | 0 | 0 |
| general | 4 | 0 | 0 | 21 | 0 | 0 |
