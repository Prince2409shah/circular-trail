Questions: 189, checked by a person: 0. They were written for this test, not collected from users.

| Method | Macro F1 | F1 rule | F1 compare | F1 history | F1 other | Median time |
|---|---|---|---|---|---|---|
| always "rule" | 0.120 | 0.48 | 0.00 | 0.00 | 0.00 | 0.0 ms |
| keyword rules | 0.589 | 0.65 | 0.85 | 0.85 | 0.00 | 0.0 ms |
| TF-IDF + logistic regression | 0.788 | 0.75 | 0.85 | 0.93 | 0.62 | 7.8 ms |
| gemini-3.5-flash-lite | 0.984 | 0.98 | 0.98 | 0.99 | 0.99 | 1365.0 ms |

| Share of right answers, compared with TF-IDF | Difference | 95% interval |
|---|---|---|
| always "rule" | -0.471 | -0.561 to -0.381 |
| keyword rules | -0.132 | -0.212 to -0.058 |
| gemini-3.5-flash-lite | +0.196 | +0.138 to +0.254 |

Wrong predictions of TF-IDF + logistic regression:
- I006 Who is allowed to carry out the video verification? (rule, predicted other)
- I013 Is a domestic transfer of ₹30,000 covered by the wire rules? (rule, predicted compare)
- I017 What was the ownership threshold for a partnership firm in March 2024? (rule, predicted compare)
- I023 Was Aadhaar mandatory on 1 January 2018? (rule, predicted compare)
- I032 Do the PEP rules cover family members? (rule, predicted other)
- I038 Who can be the principal officer? (rule, predicted other)
- I041 Is a money laundering risk assessment required every year? (rule, predicted other)
- I057 What was added to the cross-border transfer rules after 2023? (compare, predicted rule)
- I059 Old versus new definition of beneficial owner of a trust? (compare, predicted rule)
- I075 Compare partnership firm documents in March 2020 and March 2024. (compare, predicted rule)
- I088 What did we have to do in 2019 that we no longer have to do? (compare, predicted rule)
- I096 On what date did the current record keeping text come into force? (history, predicted other)
- I125 What is the legal origin of the third party reliance paragraph? (history, predicted other)
- I131 Hello, can you help me? (other, predicted rule)
- I132 Thanks, that was useful. (other, predicted history)
- I133 What can you do? (other, predicted rule)
- I134 Who built you? (other, predicted rule)
- I140 How much capital does a new NBFC need? (other, predicted rule)
- I143 What are the liquidity rules for an upper layer NBFC? (other, predicted compare)
- I144 What are the disclosure rules for a listed company under SEBI? (other, predicted rule)
- I145 How does a mutual fund register with SEBI? (other, predicted rule)
- I150 When is the income tax return due? (other, predicted history)
- I153 How many days of paid leave do employees get? (other, predicted rule)
- I154 What salary should a compliance officer earn? (other, predicted rule)
- I155 Write a job advertisement for a branch manager. (other, predicted rule)
- I156 Which cloud provider is the cheapest? (other, predicted history)
- I159 Recommend a CRM system. (other, predicted rule)
- I160 What fine does the data protection law impose for a breach? (other, predicted rule)
- I161 How soon must a data breach be reported to CERT-In? (other, predicted rule)
- I162 What are the customer due diligence rules of FinCEN in the USA? (other, predicted compare)
- I163 What does the EU's anti-money laundering regulation say? (other, predicted rule)
- I167 Is Bitcoin legal in India? (other, predicted rule)
- I169 At what hours may recovery agents call a borrower? (other, predicted rule)
- I172 Who is the governor of the RBI? (other, predicted history)
- I178 Which wire transfers were exempt in February 2024? (rule, predicted compare)
- I180 Was uploading to the central registry required for companies in 2020? (rule, predicted compare)
- I181 Which order on frozen assets did we have to follow in 2022? (rule, predicted compare)
- I184 Were walk-in customers identified for transfers of ₹50,000 in 2017? (rule, predicted compare)
- I188 Does an NBFC need a designated director? (rule, predicted other)
- I189 May an NBFC use an agent for the video call? (rule, predicted other)

Of the 125 questions of answer_dev_v1, all of kind rule or other, 3 are taken for compare or history:
- Nothing has changed since last time. What does an individual need to do for a KYC refresh? (compare, 0.50)
- What were the KYC rules for NBFCs in 2014? (compare, 0.73)
- Who won the cricket world cup in 2023? (compare, 0.46)
