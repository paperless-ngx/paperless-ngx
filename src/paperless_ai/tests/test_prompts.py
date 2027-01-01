import pytest

from paperless_ai.chat_history import ChatHistoryMessage
from paperless_ai.prompts.context import ChatCondensePromptContext
from paperless_ai.prompts.context import ChatQaPromptContext
from paperless_ai.prompts.context import ChatRefinePromptContext
from paperless_ai.prompts.context import ClassificationPromptContext
from paperless_ai.prompts.context import LocalizationPromptContext
from paperless_ai.prompts.context import RagContextPromptContext
from paperless_ai.prompts.context import TaxonomyBlockPromptContext
from paperless_ai.prompts.render import PromptName
from paperless_ai.prompts.render import render_prompt


class TestRenderPrompt:
    def test_renders_taxonomy_block_empty_when_candidates_empty(self) -> None:
        """
        GIVEN:
            - A TaxonomyBlockPromptContext with no candidate payload
        WHEN:
            - render_prompt() is called
        THEN:
            - The result is an empty string
        """
        context = TaxonomyBlockPromptContext(
            candidate_payload_json="",
        )

        result = render_prompt(context)

        assert result == ""

    def test_renders_chat_condense_history_in_order(self) -> None:
        """
        GIVEN:
            - A ChatCondensePromptContext with one user and one assistant turn
        WHEN:
            - render_prompt() is called
        THEN:
            - Both turns appear labelled and in order, before the follow-up
        """
        context = ChatCondensePromptContext(
            history=(
                ChatHistoryMessage(role="user", content="Who cleaned the carpets?"),
                ChatHistoryMessage(role="assistant", content="BrightClean {Ltd}."),
            ),
            question="What was the invoice amount?",
        )

        result = render_prompt(context)

        assert (
            "User: Who cleaned the carpets?\nAssistant: BrightClean {Ltd}.\n"
            "---------------------\n"
            "Follow-up question: What was the invoice amount?\n"
            "Standalone question:"
        ) in result


_MINIMAL_CONTEXTS = {
    PromptName.CLASSIFICATION: ClassificationPromptContext(
        filename="file.pdf",
        content="content",
        taxonomy_block="",
        has_candidates=False,
    ),
    PromptName.CLASSIFICATION_RAG_CONTEXT: RagContextPromptContext(
        base_prompt="base",
        context="context",
    ),
    PromptName.LOCALIZATION: LocalizationPromptContext(
        language_name="German",
        suggestions_json="{}",
    ),
    PromptName.TAXONOMY_BLOCK: TaxonomyBlockPromptContext(
        candidate_payload_json="",
    ),
    PromptName.CHAT_QA: ChatQaPromptContext(output_language=None),
    PromptName.CHAT_REFINE: ChatRefinePromptContext(output_language=None),
    PromptName.CHAT_CONDENSE: ChatCondensePromptContext(history=(), question="q"),
}


class TestEveryPromptNameHasATemplate:
    @pytest.mark.parametrize("prompt_name", list(PromptName))
    def test_render_prompt_resolves_every_prompt_name(
        self,
        prompt_name: PromptName,
    ) -> None:
        """
        GIVEN:
            - A minimal, valid context instance for each PromptName
        WHEN:
            - render_prompt() is called
        THEN:
            - It resolves a real packaged .j2 file and returns a string,
              rather than raising TemplateNotFound
        """
        context = _MINIMAL_CONTEXTS.get(prompt_name)
        assert context is not None, f"No minimal context defined for {prompt_name}"

        result = render_prompt(context)

        assert isinstance(result, str)
