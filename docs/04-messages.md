# Talking to workflows: Signals, Queries, Updates

| | Direction | Caller waits for a result? | In history? | HireFlow uses it for |
|---|---|---|---|---|
| **Query** | read | yes | no | `status()` for the web app; `summary()` of a job; `kit()` of an interview |
| **Signal** | write | no (fire and forget) | yes | the candidate's slot choice and offer reply; interviewer feedback; job events; closing a job |
| **Update** | read and write | yes, with the result or an error | yes, once accepted | the recruiter's review, the hiring decision, the offer approval, registering an application |

## Why Updates for decisions

When the hiring manager approves an offer, the web app must know **at once** whether it was accepted. An Update gives that answer. A Signal would only say "sent".

### Validators

An Update can have a validator, which runs **before** the Update is accepted. If the validator raises, the Update is rejected: nothing is written to the history, and the caller gets the error.

From `workflows/candidate.py`:

```python
@approve_offer.validator
def _validate_offer(self, approval: OfferApproval) -> None:
    if self.stage != Stage.AWAITING_OFFER_APPROVAL: raise ApplicationError("Not waiting ...")
    if approval.by != self.spec.hiring_manager:     raise ApplicationError("Only the hiring manager ...")
    if not salary_min <= approval.salary <= salary_max: raise ApplicationError("Salary must be within the band ...")
```

Try it: in the inbox, approve an offer above the band, or send a decision as the recruiter. The web app shows the validator's message.

## `@workflow.init`

`CandidateWorkflow.__init__` is marked `@workflow.init`, so it receives the workflow input and runs **before** any handler. The `register` Update arrives in the same request that starts the workflow ([With-Start](10-with-start.md)), and it must find every field already set.

## Signals that arrive early

The workflow changes its stage **before** it sends the email that asks for an answer. A fast reply can then never arrive while the workflow is still in the previous stage. The signal handlers ignore anything that doesn't fit the current stage.
