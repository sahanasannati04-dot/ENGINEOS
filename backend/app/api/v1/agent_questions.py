
from app.services.tools.executor import ToolExecutionError
from app.services.repository_intelligence.file_reindex import (
    refresh_file_index,
)
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models.code_modification import (
    CodeModification,
    utc_now_naive,
)
from app.models.project import Project
from app.models.repository import Repository
from app.models.user import User
from app.schemas.agent_question import (
    AgentQuestionRequest,
    AgentQuestionResponse,
    AgentToolStep,
)
from app.services.agent_question_service import (
    answer_agent_question,
)
from app.services.modification.modification_validation_service import (
    ModificationValidationService,
)

from app.services.modification.failure_recovery_service import (
    ModificationFailureRecoveryService,
)

from app.services.modification.corrective_proposal_service import (
    CorrectiveProposalService,
)

from app.services.repository.workspace_service import (
    RepositoryWorkspaceService,
)
from app.services.tools.code_modification_service import (
    AppliedModification,
    CodeModificationConflictError,
    CodeModificationFileError,
    CodeModificationService,
    CodeModificationValidationError,
    ProposedModification,
)

router = APIRouter(
    prefix="/agent-questions",
    tags=["AI Engineering Agent"],
)

workspace_service = RepositoryWorkspaceService()
modification_service = CodeModificationService()
validation_service = ModificationValidationService()
failure_recovery_service = ModificationFailureRecoveryService()
corrective_proposal_service = CorrectiveProposalService()


def _get_owned_repository(
    db: Session,
    project_id: int,
    repository_id: int,
    user_id: int,
) -> Repository:
    repository = db.scalar(
        select(Repository)
        .join(Project)
        .where(
            Repository.id == repository_id,
            Repository.project_id == project_id,
            Project.owner_id == user_id,
        )
        .with_for_update(of=Repository)
        .execution_options(populate_existing=True)
    )

    if not repository:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found.",
        )

    return repository


def _get_modification(
    db: Session,
    repository_id: int,
    modification_id: int,
) -> CodeModification:
    modification = db.scalar(
        select(CodeModification)
        .where(
            CodeModification.id == modification_id,
            CodeModification.repository_id == repository_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if not modification:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Code modification record not found.",
        )

    return modification


def _get_workspace_path(
    repository: Repository,
):
    if not repository.workspace_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Repository does not have a connected workspace.",
        )

    workspace_path = workspace_service.get_workspace_path(
        repository.workspace_id
    ).resolve()

    if not workspace_path.exists() or not workspace_path.is_dir():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository workspace does not exist.",
        )

    return workspace_path


@router.post(
    "/{project_id}/{repository_id}",
    response_model=AgentQuestionResponse,
)
def ask_agent_question(
    project_id: int,
    repository_id: int,
    question_data: AgentQuestionRequest,
    conversation_id: int | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repository = _get_owned_repository(
        db=db,
        project_id=project_id,
        repository_id=repository_id,
        user_id=current_user.id,
    )

    if not question_data.question.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question cannot be empty.",
        )

    try:
        result = answer_agent_question(
            db=db,
            repository_id=repository.id,
            question=question_data.question,
            conversation_id=conversation_id,
            user_id=current_user.id,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        )

    except ToolExecutionError as exc:
        import logging

        logging.getLogger('engineos.agent').error(
            'Agent tool execution failed: %s',
            type(exc.__cause__).__name__,
        )

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                'The engineering agent could not '
                'complete a repository tool operation.'
            ),
        ) from exc

    except RuntimeError as exc:
        import logging
        import traceback

        logger = logging.getLogger("engineos.agent")

        current_error = exc

        while current_error is not None:
            logger.error(
                "Agent failure type: %s",
                type(current_error).__name__,
            )

            for frame in traceback.extract_tb(
                current_error.__traceback__
            ):
                logger.error(
                    "Failure location: %s:%s in %s",
                    frame.filename,
                    frame.lineno,
                    frame.name,
                )

            status_code = getattr(
                current_error, "status_code", None
            )

            if status_code is None:
                status_code = getattr(
                    current_error, "code", None
                )

            if isinstance(status_code, int):
                logger.error(
                    "Provider status: %s",
                    status_code,
                )

            current_error = current_error.__cause__

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "The AI engineering agent is temporarily "
                "unavailable. Please try again later."
            ),
        ) from exc

    steps = [
        AgentToolStep(**step)
        for step in result.get("steps", [])
    ]

    return AgentQuestionResponse(
        repository_id=repository.id,
        question=question_data.question,
        answer=result["answer"],
        intent=result["intent"],
        intent_confidence=result["intent_confidence"],
        steps=steps,
    )


@router.post(
    "/{project_id}/{repository_id}/modifications/{modification_id}/reject",
)
def reject_code_modification(
    project_id: int,
    repository_id: int,
    modification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repository = _get_owned_repository(
        db=db,
        project_id=project_id,
        repository_id=repository_id,
        user_id=current_user.id,
    )

    candidate = db.scalar(
        select(CodeModification).where(
            CodeModification.id == modification_id,
            CodeModification.repository_id == repository.id,
        )
    )

    if candidate is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Modification not found.",
        )

    parent_id = candidate.parent_modification_id
    parent = None

    if parent_id is not None:
        parent = _get_modification(
            db=db,
            repository_id=repository.id,
            modification_id=parent_id,
        )

    modification = _get_modification(
        db=db,
        repository_id=repository.id,
        modification_id=modification_id,
    )

    if modification.parent_modification_id != parent_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Modification linkage changed. Retry the request.",
        )

    if (
        modification.status != "prepared"
        or not modification.approval_required
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only a prepared proposal awaiting approval can be rejected.",
        )

    if parent is not None and (
        parent.status != "validation_failed"
        or parent.recovery_status != "prepared"
        or parent.rolled_back_at is not None
        or modification.is_new_file
        or parent.file_path != modification.file_path
        or parent.applied_content != modification.original_content
        or modification.recovery_attempt
        != parent.recovery_attempt + 1
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The corrective proposal is no longer eligible for rejection.",
        )

    now = utc_now_naive()
    modification.status = "rejected"
    modification.approval_required = False
    modification.updated_at = now

    if parent is not None:
        parent.recovery_status = "error"
        parent.updated_at = now

    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The proposal rejection could not be saved.",
        ) from exc

    db.refresh(modification)

    return {
        "repository_id": repository.id,
        "modification_id": modification.id,
        "file_path": modification.file_path,
        "status": modification.status,
        "rejected": True,
        "applied": False,
        "approval_required": False,
    }


@router.post(
    "/{project_id}/{repository_id}/modifications/{modification_id}/approve",
)
def approve_code_modification(
    project_id: int,
    repository_id: int,
    modification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repository = _get_owned_repository(
        db=db,
        project_id=project_id,
        repository_id=repository_id,
        user_id=current_user.id,
    )

    candidate = db.scalar(
        select(CodeModification).where(
            CodeModification.id == modification_id,
            CodeModification.repository_id == repository.id,
        )
    )

    if candidate is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Modification not found.",
        )

    parent_id = getattr(
        candidate,
        "parent_modification_id",
        None,
    )

    parent = None

    # Lock the parent before the corrective child.
    if parent_id is not None:
        parent = _get_modification(
            db=db,
            repository_id=repository.id,
            modification_id=parent_id,
        )

    modification = _get_modification(
        db=db,
        repository_id=repository.id,
        modification_id=modification_id,
    )

    if getattr(
        modification,
        "parent_modification_id",
        None,
    ) != parent_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Modification linkage changed. Retry the request.",
        )

    if modification.status != "prepared":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only a prepared modification can be approved.",
        )

    if not modification.approval_required:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This modification does not require approval.",
        )

    if parent is not None:

        if (
            parent.status != "validation_failed"
            or parent.recovery_status != "prepared"
            or parent.rolled_back_at is not None
            or parent.file_path != modification.file_path
            or parent.applied_content
            != modification.original_content
            or modification.recovery_attempt
            != parent.recovery_attempt + 1
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "The corrective proposal is no longer "
                    "eligible for approval."
                ),
            )

    workspace_path = _get_workspace_path(repository)

    proposal = ProposedModification(
        repository_path=str(workspace_path),
        file_path=modification.file_path,
        original_content=modification.original_content,
        proposed_content=modification.proposed_content,
        diff=modification.diff,
        is_new_file=modification.is_new_file,
    )

    try:
        applied = modification_service.apply_modification(
            proposal
        )

    except CodeModificationConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "The target file changed after the proposal was prepared. "
                "Prepare a new proposal before applying this change."
            ),
        ) from exc

    except CodeModificationFileError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The target file could not be found.",
        ) from exc

    except CodeModificationValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The prepared modification is invalid.",
        ) from exc

    modification.status = "applied"
    modification.applied_content = applied.applied_content
    modification.approved_at = utc_now_naive()
    modification.applied_at = utc_now_naive()

    try:
        refresh_file_index(
            db=db,
            repository_id=repository.id,
            repository_path=str(workspace_path),
            file_path=modification.file_path,
        )
        db.commit()

    except Exception as exc:
        db.rollback()

        # Restore the original file only if it still contains
        # the content written by this approval operation.
        try:
            modification_service.rollback_modification(
                applied
            )
        except Exception:
            pass

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "The modification could not be saved. "
                "Check the repository before retrying."
            ),
        ) from exc

    db.refresh(modification)

    # The file has been applied and persisted. Validation failure
    # must not silently undo the user's approved change.
    try:
        validation_result = (
            validation_service.validate_applied_modification(
                db=db,
                repository_id=repository.id,
                modification_id=modification.id,
            )
        )

    except Exception:
        db.rollback()

        validation_result = {
            "status": "error",
            "message": (
                "The modification was applied, but automatic "
                "validation could not be completed."
            ),
        }

    # Analyze failed validation without changing approved files.
    if (
        isinstance(validation_result, dict)
        and isinstance(validation_result.get("validation"), dict)
        and validation_result["validation"].get("passed") is False
    ):
        try:
            modification = _get_modification(
                db=db,
                repository_id=repository.id,
                modification_id=modification.id,
            )

            if (
                modification.status != "validation_failed"
                or modification.recovery_status != "pending"
            ):
                raise ValueError(
                    "Modification is no longer eligible for recovery."
                )

            modification.recovery_status = "generating"
            db.commit()

            recovery_context = failure_recovery_service.analyze_failure(
                db=db,
                repository_id=repository.id,
                modification_id=modification.id,
                validation_result=validation_result,
            )
            validation_result["recovery"] = (
                failure_recovery_service.build_result(recovery_context)
            )
        except Exception:
            db.rollback()
            validation_result["recovery"] = {
                "status": "error",
                "message": (
                    "Automatic failure analysis could not be completed."
                ),
            }

    # Prepare a corrective proposal without applying it.
    recovery_result = validation_result.get("recovery")

    if (
        isinstance(recovery_result, dict)
        and recovery_result.get("requires_bug_analysis") is True
    ):
        try:
            validation_result["corrective_proposal"] = (
                corrective_proposal_service.prepare_correction(
                    db=db,
                    repository_id=repository.id,
                    modification_id=modification.id,
                    recovery_result=recovery_result,
                )
            )
        except Exception:
            db.rollback()
            validation_result["corrective_proposal"] = {
                "status": "error",
                "message": (
                    "The corrective proposal could not be prepared."
                ),
            }

    modification = _get_modification(
        db=db,
        repository_id=repository.id,
        modification_id=modification.id,
    )

    if (
        modification.status == "validation_failed"
        and modification.recovery_status in (
            "pending",
            "generating",
        )
    ):

        correction = validation_result.get(
            "corrective_proposal"
        )

        correction = (
            correction
            if isinstance(correction, dict)
            else {}
        )

        correction_status = correction.get("status")

        if correction_status in (
            "prepared",
            "already_exists",
        ):
            modification.recovery_status = "prepared"

        elif correction_status == "recovery_limit_reached":
            modification.recovery_status = "limit_reached"

        elif correction_status in (
            "no_fix",
            "not_required",
        ):
            modification.recovery_status = "no_fix"

        else:
            modification.recovery_status = "error"

        db.commit()

    db.refresh(modification)

    return {
        "repository_id": repository.id,
        "modification_id": modification.id,
        "file_path": modification.file_path,
        "status": modification.status,
        "recovery_status": modification.recovery_status,
        "applied": modification.status in (
            "applied",
            "validated",
            "validation_failed",
        ),
        "approval_required": modification.approval_required,
        "is_new_file": modification.is_new_file,
        "validation": validation_result,
    }


@router.post(
    "/{project_id}/{repository_id}/modifications/{modification_id}/rollback",
)
def rollback_code_modification(
    project_id: int,
    repository_id: int,
    modification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repository = _get_owned_repository(
        db=db,
        project_id=project_id,
        repository_id=repository_id,
        user_id=current_user.id,
    )

    modification = _get_modification(
        db=db,
        repository_id=repository.id,
        modification_id=modification_id,
    )

    allowed_statuses = {
        "applied",
        "validated",
        "validation_failed",
    }

    if modification.status not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Only an applied or validated modification "
                "can be rolled back."
            ),
        )

    if modification.recovery_status in (
        "pending",
        "generating",
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Recovery is currently active. "
                "Resolve recovery before rolling back."
            ),
        )

    if modification.applied_content is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Applied content is unavailable for rollback.",
        )

    workspace_path = _get_workspace_path(repository)

    applied_modification = AppliedModification(
        repository_path=str(workspace_path),
        file_path=modification.file_path,
        original_content=modification.original_content,
        applied_content=modification.applied_content,
        diff=modification.diff,
        is_new_file=modification.is_new_file,
    )

    try:
        modification_service.rollback_modification(
            applied_modification
        )

    except CodeModificationConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "The target file has changed since the modification "
                "was applied. Automatic rollback was stopped to "
                "protect the newer file contents."
            ),
        ) from exc

    except CodeModificationFileError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The target file could not be found.",
        ) from exc

    except CodeModificationValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The rollback operation is invalid.",
        ) from exc

    modification.status = "rolled_back"
    modification.recovery_status = "not_started"
    modification.rolled_back_at = utc_now_naive()

    try:
        refresh_file_index(
            db=db,
            repository_id=repository.id,
            repository_path=str(workspace_path),
            file_path=modification.file_path,
            deleted=modification.is_new_file,
        )
        db.commit()

    except Exception as exc:
        db.rollback()

        # Restore the applied content if the database update failed.
        # For a newly created file, this recreates the deleted file.
        # The write service still checks for conflicting file contents.
        try:
            restore_proposal = ProposedModification(
                repository_path=str(workspace_path),
                file_path=modification.file_path,
                original_content=modification.original_content,
                proposed_content=modification.applied_content,
                diff=modification.diff,
                is_new_file=modification.is_new_file,
            )

            modification_service.apply_modification(
                restore_proposal
            )
        except Exception:
            pass

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                "Rollback could not be saved. "
                "Check the repository state before retrying."
            ),
        ) from exc

    db.refresh(modification)

    return {
        "repository_id": repository.id,
        "modification_id": modification.id,
        "file_path": modification.file_path,
        "status": modification.status,
        "rolled_back": True,
        "is_new_file": modification.is_new_file,
    }



@router.post(
    "/{project_id}/{repository_id}/modifications/{modification_id}/resolve-recovery",
)
def resolve_modification_recovery(
    project_id: int,
    repository_id: int,
    modification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Resolve interrupted recovery without modifying repository files.
    """

    repository = _get_owned_repository(
        db=db,
        project_id=project_id,
        repository_id=repository_id,
        user_id=current_user.id,
    )

    modification = _get_modification(
        db=db,
        repository_id=repository.id,
        modification_id=modification_id,
    )

    if modification.status != "validation_failed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only failed modifications can resolve recovery.",
        )

    if modification.recovery_status not in (
        "pending",
        "generating",
        "error",
        "prepared",
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Recovery is not eligible for resolution.",
        )

    existing = db.scalar(
        select(CodeModification).where(
            CodeModification.parent_modification_id
            == modification.id
        )
    )

    corrective_modification_id = None

    if existing is not None:

        if (
            existing.repository_id != repository.id
            or existing.file_path != modification.file_path
            or existing.recovery_attempt
            != modification.recovery_attempt + 1
            or existing.original_content
            != modification.applied_content
            or existing.is_new_file
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Invalid corrective modification linkage.",
            )

        if existing.status == "prepared":
            modification.recovery_status = "prepared"
            corrective_modification_id = existing.id
            next_action = "await_approval"
            approval_required = True
        elif existing.status == "rejected":
            modification.recovery_status = "error"
            corrective_modification_id = None
            next_action = "manual_review"
            approval_required = False
        else:
            modification.recovery_status = "prepared"
            corrective_modification_id = existing.id
            next_action = "review_existing_correction"
            approval_required = False

    else:

        modification.recovery_status = "error"
        next_action = "manual_review"
        approval_required = False

    modification.updated_at = utc_now_naive()

    result = {
        "repository_id": repository.id,
        "modification_id": modification.id,
        "status": modification.status,
        "recovery_status": modification.recovery_status,
        "corrective_modification_id": corrective_modification_id,
        "approval_required": approval_required,
        "repository_files_modified": False,
        "next_action": next_action,
    }

    try:
        db.commit()

    except Exception as exc:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Recovery resolution could not be saved.",
        ) from exc

    return result



def _serialize_modification_review(
    modification: CodeModification,
    include_content: bool = False,
):
    result = {
        "modification_id": modification.id,
        "repository_id": modification.repository_id,
        "parent_modification_id": (
            modification.parent_modification_id
        ),
        "file_path": modification.file_path,
        "status": modification.status,
        "is_new_file": modification.is_new_file,
        "approval_required": (
            modification.approval_required
            and modification.status == "prepared"
        ),
        "recovery_attempt": modification.recovery_attempt,
        "recovery_status": modification.recovery_status,
        "created_at": modification.created_at,
        "updated_at": modification.updated_at,
        "approved_at": modification.approved_at,
        "applied_at": modification.applied_at,
        "rolled_back_at": modification.rolled_back_at,
    }

    if include_content:
        result.update(
            {
                "original_content": (
                    modification.original_content
                ),
                "proposed_content": (
                    modification.proposed_content
                ),
                "applied_content": (
                    modification.applied_content
                ),
                "diff": modification.diff,
            }
        )

    return result

def _get_review_repository(
    db: Session,
    project_id: int,
    repository_id: int,
    user_id: int,
):
    repository = db.scalar(
        select(Repository)
        .join(Project)
        .where(
            Repository.id == repository_id,
            Repository.project_id == project_id,
            Project.owner_id == user_id,
        )
    )

    if repository is None:
        raise HTTPException(
            status_code=404,
            detail="Repository not found.",
        )

    return repository

@router.get(
    "/{project_id}/{repository_id}/modifications"
)
def list_repository_modifications(
    project_id: int,
    repository_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repository = _get_review_repository(
        db=db,
        project_id=project_id,
        repository_id=repository_id,
        user_id=current_user.id,
    )

    modifications = db.scalars(
        select(CodeModification)
        .where(
            CodeModification.repository_id == repository.id
        )
        .order_by(
            CodeModification.created_at.desc(),
            CodeModification.id.desc(),
        )
    ).all()

    return [
        _serialize_modification_review(modification)
        for modification in modifications
    ]

@router.get(
    "/{project_id}/{repository_id}/modifications/"
    "{modification_id}"
)
def get_modification_review(
    project_id: int,
    repository_id: int,
    modification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repository = _get_review_repository(
        db=db,
        project_id=project_id,
        repository_id=repository_id,
        user_id=current_user.id,
    )

    modification = db.scalar(
        select(CodeModification)
        .where(
            CodeModification.id == modification_id,
            CodeModification.repository_id == repository.id,
        )
    )

    if modification is None:
        raise HTTPException(
            status_code=404,
            detail="Modification not found.",
        )

    return _serialize_modification_review(
        modification,
        include_content=True,
    )
