# Decision register

Each ambiguity in the data or contract, the rule the code applies and why. Rules are applied in this order: eligibility, scope cap, ad limit, secondary limit, primary objective.

| Rule | Choice | Reason |
| --- | --- | --- |
| Controlling report | Among reports for a delivery and event (or metric), the latest by `reported_on` controls; on a tie a signed or final reconciliation beats a snapshot. A non-reconciled operational or dashboard export (definition reads operational, dashboard export, rolling, repeated submissions or at refresh time, and is not signed, final or reconciled) never overrides another visible report for the same delivery, however late it is dated; it controls only when it is the only one | Later reports revise earlier ones; the as_of filter already removed future reports. A rolling export that counts repeat submissions measures demand, not the qualifying outcome, so a later export must not replace the signed reconciliation |
| Placeholder definitions | Reports whose `measurement_definition` says placeholder are ignored | A dashboard placeholder is not a measurement |
| Open review | A controlling report with a null value and `settles_on` after `as_of` gives `pending`; a null value with no future settle date gives `unavailable` | The contract separates not yet known from not available |
| Pooling | All deliveries of one (ad, scope) pair are summed: spend, outcomes, numerators, denominators. If any delivery is pending, the pair is pending | Rates must be ratios of sums, not averages of rates; a partial sum would look cheaper than it is |
| Cost per outcome | spend / confirmed outcomes; lower ranks first, ties by more outcomes; zero outcomes is `unavailable` | Matches the objective definition; avoids dividing by zero |
| Net value | outcomes x (value - incentive) - spend; ranked by net per dollar spent, highest first. Per-outcome value, in precedence: (1) contribution in the governing signed ad limit, (2) signed per-ad terms stated in the request text with `effective_on` <= `as_of`, (3) the request's `outcome_value_usd`. Request terms that are unsigned/proposed/draft or take effect after `as_of`, or no value at all, give primary `unavailable` with `value` null, so the pair is not fundable; block projections use the same per-pair value | Per-dollar ranking lets a greedy fill spend the budget where return is highest. The contract defines `unavailable` as no usable value at the cutoff; `pending` is reserved for an outcome report still expected to settle. Numbers in the request are extracted by the parser but kept only if the same dollar figure and ad id appear verbatim in the text, and the signed/date checks run in code |
| Max confirmed outcomes | Value is the outcome count, ranked highest first | Direct reading of the objective |
| Secondary pending vs unavailable | Same rule as the primary; either non-confirmed state makes the pair unfundable | Spending needs the limit confirmed |
| Limit comparison | Exact fractions: rate x 100 against the limit as a decimal, so 47/50 against a 94% floor passes | Floating point would flip boundary cases |
| Eligible scopes only | Metrics and allocations cover only `eligible = 1` scopes | Ineligible markets, audiences or placements cannot be funded |
| Governing ad limit | Per (scope, ad): latest limit with `effective_on` <= `as_of`; limits the interpreter marks future or superseded are excluded; a $0 cap blocks the pair | A not-yet-effective limit does not bind yet; $0 means do not fund |
| Allocation | Greedy in rank order; amount = min(ad limit, scope room, budget left, shared cap room); several ads may share a scope; leftover money stays unallocated | Spending evidence does not support is left out, and the plan explains why |
| Block mode | When the request books one signed block: projected outcomes = floor(block price / historical spend x historical outcomes); net = projected x (contribution - incentive) - price; at most one block; net must be positive; best block by the objective | Blocks are all-or-nothing purchases, so a partial split is invalid |
| Shared caps | A cap covering several ads applies from the request text; per ad set, the latest cap effective by `as_of` | Later caps replace earlier ones; one pool bounds the combined spend |
| Test feasibility | Cost = per-arm cost x arms + fees, compared with `unallocated_budget_usd` (the rollout leftover). Ready date = start (default `as_of`) + delivery days + reporting days, compared with the result-by date | Tests are paid from what the rollout leaves; results must be usable before the deadline |
| Test cost placement | Proposed test cost appears in `comparisons_json` only, never in `unallocated_budget_usd` | Output contract |
| Evidence refs | Built from records the tools returned for the case, filtered again against the trace's opened IDs, then checked to exist and be dated <= `as_of` | A citation counts only if the agent opened it |
| Named reference deliveries | Every `delivery_...` the request names is opened through the tools (delivery, scope, ad, then as_of-filtered outcome and secondary reports) and cited with a detail giving the verdict. Code accepts it as a benchmark only if it sits in an eligible scope of the case (then it is already pooled) or it is the same campaign, same market and audience as an eligible scope and reports the request's qualifying event by `as_of`; otherwise it is context only (other client or peer ad, other market, ineligible past-campaign scope, funnel-only reports, delivered after `as_of`). A reference never changes the allocation; the verdict goes to the writer, which must state it in the rationale | The request asks whether a past report is a usable benchmark; the answer must come from the data, and the worked sample (peer delivery cited with why it cannot set a benchmark) cites the delivery with the reason |
| Guard fallback | If budget, eligibility, cap, fundability or scope-membership guards fail, allocations are emptied and the whole budget is left unallocated | The safe failure is to spend nothing |
| Numbers in prose | The writer may quote only numbers present in the facts, plus differences and ratios of a small pool of decision numbers; otherwise a template replaces the text | The model must not invent or mis-state a scored figure |
| Untrusted text | Request, ad copy, limit reasons and briefs are data in tagged blocks; perception returns typed fields; allocation rules never read the raw text | Prompt injection by design is closed off |

## Rejected alternatives

- **Single tool-using agent loop.** Natural fit for the brief, but results vary between runs and cost is 5 to 10 times higher (about 10 turns per case over 500 cases). Arithmetic would still need calculator tools.
- **One-shot planner with a verifier.** Cheap in calls, but on scope-heavy cases the evidence pack is large and the model hallucinated numbers and IDs, so the verifier would overwrite most of the plan anyway.
- **Pure rules.** Cannot read ad-limit conditions, creative requirements, shared caps or other free-text constraints, and cannot describe creatives. The task also asks for a model-driven solution.

## Known failure modes

- **Parser misreading a request family.** A constraint phrased in a way the parser did not extract (a minimum, an exclusion, a shared cap, a block booking) is not applied, so the plan can fund something it should not.
- **Creative-condition judgement on media.** Whether an image or video meets an ad-limit condition rests on the model's reading of sampled frames and can be wrong.
- **Request families unseen in the 37 samples.** The rules were checked on the samples; a new wording or limit style in the scored set may be handled by a fallback, which is recorded in the trace.
