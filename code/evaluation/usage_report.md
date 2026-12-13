# Token usage and cost report

Requests in run: 500

## Agent run

Fresh calls went to the API in this run and are billed at the cost shown. Cache-replayed calls were served from the on-disk response cache (no API call, $0 in this run); their original cost is what the call cost when it was first made. Token counts cover fresh calls only.

| Provider | Model | Calls | Fresh API calls | Cache-replayed calls | Input tokens (fresh) | Output tokens (fresh) | Cache-read tokens (fresh) | Cost of fresh calls USD | Original cost of replayed calls USD |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Anthropic | claude-sonnet-5-5 | 1366 | 692 | 674 | 3,578,833 | 335,700 | 0 | 10.5147 | 6.5899 |
| Anthropic | claude-sonnet-5-5 (one-time media pass) | 55 | 0 | 55 | 0 | 0 | 0 | 0.0000 | 0.6898 |
| **Total** | | 1421 | 692 | 729 | 3,578,833 | 335,700 | 0 | 10.5147 | 7.2797 |

- Total model calls: 1421 (692 fresh API calls, 729 replayed from cache)
- Fresh-call tokens: 3,914,533 (input 3,578,833, output 335,700, cache-read 0)
- Cost of fresh calls in this run: $10.5147
- Original cost of cache-replayed calls: $7.2797
- Total estimated cost: $17.7944 (fresh plus original cost of replayed calls, i.e. the cost of this run on a cold cache)
- One-time media pass: 55 creatives described once each (0 fresh, 55 from the media cache), original cost $0.6898
- Average fresh-call tokens per request: 7,829
- Estimated cost per request (cold cache): $0.03559

## Evaluator judge calls

| Provider | Model | Calls | Fresh API calls | Cache-replayed calls | Input tokens (fresh) | Output tokens (fresh) | Cache-read tokens (fresh) | Cost of fresh calls USD | Original cost of replayed calls USD |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Anthropic | claude-haiku-5-5 | 1000 | 1000 | 0 | 3,735,019 | 775,170 | 0 | 0.7611 | 0.0000 |
| **Total** | | 1000 | 1000 | 0 | 3,735,019 | 775,170 | 0 | 0.7611 | 0.0000 |

Judge cost is separate from the agent run and is not included above.
