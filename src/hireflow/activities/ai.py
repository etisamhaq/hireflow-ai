"""The one activity every agent uses to think: a chat completion call.

Keeping the model call in an activity is what makes the agents durable: the result is saved in
the workflow's history, so after a crash the workflow replays it instead of calling (and paying
for) the model again. Retries, timeouts and the Groq -> Cloudflare fallback all live here.
"""

from temporalio import activity

from hireflow.llm import providers
from hireflow.shared import LLMRequest, LLMResponse


@activity.defn
async def llm_chat(request: LLMRequest) -> LLMResponse:
    response = await providers.chat(request)
    activity.logger.info(
        "agent=%s provider=%s model=%s tokens=%d",
        request.agent, response.provider, response.model, response.tokens,
    )
    return response


ALL = [llm_chat]
