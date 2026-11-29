"""
Confidence-gated retry agent for tau2-bench.

Wraps LLMAgent: after each generated step, scores it with GCN+NLI.
If confidence < threshold, removes the bad step and regenerates with a retry hint,
up to max_retries times.

Registered as 'confidence_harness_agent' in tau2 registry (see run_harness.py).

Environment variables (read by create_confidence_harness_agent):
    CONFIDENCE_CHECKPOINT   comma-separated .pt file path(s), e.g. "seed0.pt,seed1.pt"
    CONFIDENCE_THRESHOLD    float, default 0.5
    CONFIDENCE_MAX_RETRIES  int, default 3
    CONFIDENCE_RETRY_LLM    model for retry step, e.g. "gpt-4o-mini" (optional, defaults to main llm)
    CONFIDENCE_RETRY_API_KEY  API key for retry model (optional, defaults to OPENAI_API_KEY)
"""
from __future__ import annotations

import os
from typing import Optional

from loguru import logger

from tau2.agent.llm_agent import LLMAgent, LLMAgentState
from tau2.data_model.message import (
    AssistantMessage,
    MultiToolMessage,
    ToolMessage,
    SystemMessage,
    UserMessage,
)
from tau2.environment.tool import Tool
from tau2.utils.llm_utils import generate

RETRY_PROMPT = (
    "An independent confidence scorer has flagged your previous action as potentially incorrect "
    "(confidence below threshold). This does not mean it is definitely wrong — review the full "
    "conversation and policy carefully, then either confirm your previous action is correct or "
    "provide a corrected action."
)


class ConfidenceHarnessAgent(LLMAgent):
    """LLMAgent with confidence-gated retry on each step."""

    def __init__(
        self,
        tools: list[Tool],
        domain_policy: str,
        llm: str,
        llm_args: Optional[dict] = None,
        scorer=None,
        threshold: float = 0.5,
        max_retries: int = 3,
        retry_llm: Optional[str] = None,
        retry_llm_args: Optional[dict] = None,
    ):
        super().__init__(tools=tools, domain_policy=domain_policy, llm=llm, llm_args=llm_args)
        # Import here so the agent can be constructed without models installed
        from harness.scorer import ConfidenceScorer
        self.scorer = scorer if scorer is not None else ConfidenceScorer()
        self.threshold = threshold
        self.max_retries = max_retries
        self.retry_llm = retry_llm
        self.retry_llm_args = retry_llm_args or {}
        self._all_nodes: list[dict] = []

    # ------------------------------------------------------------------
    # State init — reset per-task node list
    # ------------------------------------------------------------------

    def get_init_state(self, message_history=None) -> LLMAgentState:
        self._all_nodes = []
        return super().get_init_state(message_history)

    # ------------------------------------------------------------------
    # Incremental node tracking
    # ------------------------------------------------------------------

    def _add_user_turn(self, msg: UserMessage) -> None:
        from gibs.graph.step_graph import verbalize_utterance
        text = verbalize_utterance(msg.content or "")
        self._all_nodes.append({
            "id": f"u{len(self._all_nodes)}",
            "type": "UserTurn",
            "op_text": text,
            "result_text": text,
        })

    def _add_agent_step(self, response: AssistantMessage) -> None:
        from gibs.graph.step_graph import verbalize_tool_call, verbalize_utterance
        idx = len(self._all_nodes)
        if response.tool_calls:
            tc = response.tool_calls[0]
            args = tc.arguments if isinstance(tc.arguments, dict) else {}
            op = verbalize_tool_call(tc.name, args)
            self._all_nodes.append({
                "id": f"s{idx}",
                "type": "AgentStep",
                "kind": "tool_call",
                "op_text": op,
                "result_text": "",       # filled in after tool execution
                "_tc_id": tc.id,
            })
        else:
            text = verbalize_utterance(response.content or "")
            self._all_nodes.append({
                "id": f"s{idx}",
                "type": "AgentStep",
                "kind": "message",
                "op_text": text,
                "result_text": text,
            })

    def _update_tool_result(self, tool_messages) -> None:
        """Fill result_text of the matching pending tool_call node."""
        from gibs.graph.step_graph import verbalize_observation
        id_to_tm = {tm.id: tm for tm in tool_messages}
        for n in reversed(self._all_nodes):
            if n.get("kind") == "tool_call" and n.get("_tc_id") in id_to_tm:
                tm = id_to_tm[n["_tc_id"]]
                n["result_text"] = verbalize_observation(
                    tm.content or "", bool(getattr(tm, "error", False))
                )
                break

    # ------------------------------------------------------------------
    # Core override
    # ------------------------------------------------------------------

    def generate_next_message(
        self, message, state: LLMAgentState
    ) -> tuple[AssistantMessage, LLMAgentState]:
        # 1. Update node history with incoming message
        if isinstance(message, UserMessage):
            self._add_user_turn(message)
        elif isinstance(message, MultiToolMessage):
            self._update_tool_result(message.tool_messages)
        elif isinstance(message, ToolMessage):
            # tau2 sends a single ToolMessage (not Multi) when there is one tool call
            self._update_tool_result([message])

        # 2. Generate initial response via parent
        response, state = super().generate_next_message(message, state)
        self._add_agent_step(response)

        # 3. Confidence-gated retry loop
        retries = 0
        while retries < self.max_retries:
            conf = self.scorer.score(self._all_nodes, self.domain_policy)
            if conf >= self.threshold:
                break
            logger.info(
                f"[harness] conf={conf:.3f} < {self.threshold} — retry {retries + 1}/{self.max_retries}"
            )
            # Remove bad response from state and node list
            state.messages.pop()
            self._all_nodes.pop()

            # Regenerate with the retry hint appended to the system prompt. Qwen's chat
            # template rejects a second system message ("System message must be at the beginning").
            system_text = "\n\n".join(m.content or "" for m in state.system_messages)
            retry_sys = SystemMessage(role="system", content=f"{system_text}\n\n{RETRY_PROMPT}")
            msgs = [retry_sys] + state.messages
            retry_model = self.retry_llm or self.llm
            retry_args = self.retry_llm_args if self.retry_llm else self.llm_args
            response = generate(
                model=retry_model,
                tools=self.tools,
                messages=msgs,
                call_name="harness_retry",
                **retry_args,
            )
            state.messages.append(response)
            self._add_agent_step(response)
            retries += 1

        return response, state


# ------------------------------------------------------------------
# Factory for tau2 registry
# ------------------------------------------------------------------

def create_confidence_harness_agent(tools, domain_policy, **kwargs):
    """
    Factory registered as 'confidence_harness_agent'.
    Reads configuration from environment variables.
    """
    from harness.scorer import get_shared_scorer

    ckpt_env = os.environ.get("CONFIDENCE_CHECKPOINT", "")
    threshold = float(os.environ.get("CONFIDENCE_THRESHOLD", "0.6"))
    max_retries = int(os.environ.get("CONFIDENCE_MAX_RETRIES", "3"))
    retry_llm = os.environ.get("CONFIDENCE_RETRY_LLM", "")
    retry_api_key = os.environ.get("CONFIDENCE_RETRY_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")
    retry_api_base = os.environ.get("CONFIDENCE_RETRY_API_BASE", "https://api.openai.com/v1")
    retry_llm_args = {"api_key": retry_api_key, "api_base": retry_api_base} if retry_llm and retry_api_key else None

    ckpt_paths = [p.strip() for p in ckpt_env.split(",") if p.strip()] if ckpt_env else None
    scorer = get_shared_scorer(ckpt_paths)  # loaded once, reused by every simulation

    if scorer.loaded:
        logger.info(f"[harness] Loaded {len(scorer.models)} model(s), threshold={threshold}")
    else:
        logger.warning("[harness] No checkpoint — running in stub mode (no retries)")

    return ConfidenceHarnessAgent(
        tools=tools,
        domain_policy=domain_policy,
        llm=kwargs.get("llm"),
        llm_args=kwargs.get("llm_args"),
        scorer=scorer,
        threshold=threshold,
        max_retries=max_retries,
        retry_llm=retry_llm or None,
        retry_llm_args=retry_llm_args,
    )
