"""Empty-credit errors: only the owner who pays with their own key is told why."""

from uuid import uuid4

import pytest

from app.services import dialogue, inquiry, summary_discussion
from app.services.ai_usage import AttributedKey
from app.services.model_client import ModelCallError
from app.services.teacher_ai_settings import CREDITS_EXHAUSTED_DETAIL, uses_own_key


def test_uses_own_key_is_true_only_for_the_owners_personal_key() -> None:
    owner = uuid4()

    assert uses_own_key(AttributedKey("key", owner, "teacher"), owner)
    assert not uses_own_key(AttributedKey("key", owner, "server"), owner)
    assert not uses_own_key(AttributedKey("key", owner, "teacher"), uuid4())
    assert not uses_own_key("key", owner)


def test_inquiry_names_empty_credit_only_for_the_payer() -> None:
    explained = inquiry._model_failure(ModelCallError(402), own_key=True)
    generic = inquiry._model_failure(ModelCallError(402))

    assert explained.status_code == 502
    assert explained.detail == CREDITS_EXHAUSTED_DETAIL
    assert generic.status_code == 502
    assert generic.detail == "Inquiry generation failed"


def test_discussion_names_empty_credit_only_for_the_payer() -> None:
    explained = summary_discussion._model_failure(ModelCallError(402), own_key=True)
    generic = summary_discussion._model_failure(ModelCallError(402))

    assert explained.status_code == 502
    assert explained.detail == CREDITS_EXHAUSTED_DETAIL
    assert generic.status_code == 502
    assert generic.detail == "Summary discussion failed"


@pytest.mark.parametrize("status_code", [429, 503])
def test_other_provider_failures_keep_their_copy_for_the_payer(
    status_code: int,
) -> None:
    explained = inquiry._model_failure(ModelCallError(status_code), own_key=True)

    assert explained.status_code == 503
    assert explained.detail == "Inquiry generation failed"


def test_student_dialogue_stays_generic_when_credit_is_empty() -> None:
    mapped = dialogue._model_http(ModelCallError(402))

    assert mapped.status_code == 502
    assert mapped.detail == "Model call failed"
