"""Prompt registry (AI-native architecture §4.7).

Prompts are data: ``ai.prompt`` names a key, ``ai.prompt_version`` holds versioned texts with their
output schema. Code refers to a key; the approved version is resolved at run time and recorded on
every invocation. The built-in prompts of ``fortunex.docintel`` are version 1 of their keys,
approved by the release that ships them (reviewed in code review), and created per group on first
use or by ``seed_ai_prompts``. A later version is created as DRAFT and approved after evaluation;
approving it retires the previous one.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from fortunex.docintel.prompts import BUILTIN_BY_KEY, BUILTIN_PROMPTS, BuiltinPrompt
from fortunex.docintel.schemas import schema_hash
from fortunex.platform.ai.domain.rules import PromptStatus
from fortunex.platform.ai.models import Prompt, PromptVersion
from fortunex.shared_kernel.domain.errors import BusinessRuleViolation, InvalidStateTransition

SHIPPED_NOTE = "Built-in version shipped with the release"


class NoApprovedPrompt(BusinessRuleViolation):
    code = "ai_unavailable"
    default_message = "No approved prompt version is available for this task."


def _create_builtin(group_id: UUID, builtin: BuiltinPrompt) -> PromptVersion:
    prompt, _ = Prompt.objects.get_or_create(
        group_id=group_id, key=builtin.key, defaults={"description": builtin.description}
    )
    existing = prompt.versions.filter(version_no=1).first()
    if existing is not None:
        return existing
    return PromptVersion.objects.create(
        group_id=group_id,
        prompt=prompt,
        version_no=1,
        template=builtin.template,
        output_schema=builtin.output_schema,
        schema_hash=schema_hash(builtin.output_schema),
        status=PromptStatus.APPROVED,
        approved_at=timezone.now(),
        note=SHIPPED_NOTE,
    )


def seed_builtin_prompts(group_id: UUID) -> int:
    """Create the built-in prompts missing in ``group_id``. Returns how many versions were created."""
    created = 0
    for builtin in BUILTIN_PROMPTS:
        if not PromptVersion.objects.filter(group_id=group_id, prompt__key=builtin.key).exists():
            with transaction.atomic():
                _create_builtin(group_id, builtin)
            created += 1
    return created


def resolve(group_id: UUID, key: str) -> PromptVersion:
    version = (
        PromptVersion.objects.select_related("prompt")
        .filter(group_id=group_id, prompt__key=key, status=PromptStatus.APPROVED)
        .first()
    )
    if version is not None:
        return version
    builtin = BUILTIN_BY_KEY.get(key)
    if builtin is None or PromptVersion.objects.filter(group_id=group_id, prompt__key=key).exists():
        raise NoApprovedPrompt(f"No approved version of prompt {key}.")
    try:
        with transaction.atomic():
            return _create_builtin(group_id, builtin)
    except IntegrityError:  # another worker created it at the same moment
        return PromptVersion.objects.get(group_id=group_id, prompt__key=key, status=PromptStatus.APPROVED)


@transaction.atomic
def approve(version_id: UUID, *, user_id: UUID, eval_score: float | None) -> PromptVersion:
    """Approve a tested version; the previously approved version of the prompt is retired."""
    version = PromptVersion.objects.select_for_update().get(pk=version_id)
    if version.status not in (PromptStatus.DRAFT, PromptStatus.TESTING):
        raise InvalidStateTransition("Only a draft or testing prompt version can be approved.")
    for old in PromptVersion.objects.select_for_update().filter(
        prompt_id=version.prompt_id, status=PromptStatus.APPROVED
    ):
        old.status = PromptStatus.RETIRED
        old.save(update_fields=["status", "updated_at", "updated_by", "row_version"])
    version.status = PromptStatus.APPROVED
    version.approved_by_id = user_id
    version.approved_at = timezone.now()
    if eval_score is not None:
        version.eval_score = Decimal(str(eval_score))
    version.save()
    return version
