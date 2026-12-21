Tickets: 100 | accuracy: 0.730 | macro-F1: 0.689

| label | precision | recall | F1 | n |
|---|---|---|---|---|
| billing | 0.615 | 0.960 | 0.750 | 25 |
| technical | 0.852 | 0.920 | 0.885 | 25 |
| escalate | 0.778 | 0.840 | 0.808 | 25 |
| general | 0.714 | 0.200 | 0.312 | 25 |

Confusion matrix (rows = true label, columns = predicted)

| | billing | technical | escalate | general | rejected | error |
|---|---|---|---|---|---|---|
| billing | 24 | 0 | 1 | 0 | 0 | 0 |
| technical | 0 | 23 | 2 | 0 | 0 | 0 |
| escalate | 2 | 0 | 21 | 2 | 0 | 0 |
| general | 13 | 4 | 3 | 5 | 0 | 0 |
