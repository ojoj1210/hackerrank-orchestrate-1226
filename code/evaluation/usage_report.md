# Token usage and cost report

Requests in run: 500

## Agent run

Fresh calls went to the API in this run and are billed at the cost shown. Cache-replayed calls were served from the on-disk response cache (no API call, $0 in this run); their original cost is what the call cost when it was first made. Token counts cover fresh calls only.

| Provider | Model | Calls | Fresh API calls | Cache-replayed calls | Input tokens (fresh) | Output tokens (fresh) | Cache-read tokens (fresh) | Cost of fresh calls USD | Original cost of replayed calls USD |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Anthropic | claude-sonnet-5-5 | 1505 | 113 | 1392 | 264,698 | 38,163 | 0 | 0.9110 | 16.8165 |
| Anthropic | claude-sonnet-5-5 (one-time media pass) | 55 | 0 | 55 | 0 | 0 | 0 | 0.0000 | 0.6898 |
| **Total** | | 1560 | 113 | 1447 | 264,698 | 38,163 | 0 | 0.9110 | 17.5063 |

- Total model calls: 1560 (113 fresh API calls, 1447 replayed from cache)
- Fresh-call tokens: 302,861 (input 264,698, output 38,163, cache-read 0)
- Cost of fresh calls in this run: $0.9110
- Original cost of cache-replayed calls: $17.5063
- Total estimated cost: $18.4174 (fresh plus original cost of replayed calls, i.e. the cost of this run on a cold cache)
- One-time media pass: 55 creatives described once each (0 fresh, 55 from the media cache), original cost $0.6898
- Average fresh-call tokens per request: 606
- Estimated cost per request (cold cache): $0.03683

## Evaluator judge calls

| Provider | Model | Calls | Fresh API calls | Cache-replayed calls | Input tokens (fresh) | Output tokens (fresh) | Cache-read tokens (fresh) | Cost of fresh calls USD | Original cost of replayed calls USD |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Anthropic | claude-haiku-5-5 | 1134 | 1134 | 0 | 4,299,879 | 879,795 | 0 | 0.8699 | 0.0000 |
| **Total** | | 1134 | 1134 | 0 | 4,299,879 | 879,795 | 0 | 0.8699 | 0.0000 |

Judge cost is separate from the agent run and is not included above.
