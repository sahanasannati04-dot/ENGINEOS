
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.repository import Repository
from app.services.repository.workspace_service import (
    RepositoryWorkspaceService,
)
from app.services.tools.code_modification_service import (
    CodeModificationService,
    ProposedModification,
)
from app.services.tools.code_search_tool import search_code


workspace_service = RepositoryWorkspaceService()
modification_service = CodeModificationService()


def _get_repository_workspace_path(
    db: Session,
    repository_id: int,
) -> str:
    """Resolve the workspace belonging to the selected repository."""

    repository = db.scalar(
        select(Repository)
        .join(Project)
        .where(Repository.id == repository_id)
    )

    if not repository:
        raise ValueError("Repository not found.")

    if not repository.workspace_id:
        raise ValueError(
            "Repository does not have a connected workspace."
        )

    workspace_path = workspace_service.get_workspace_path(
        repository.workspace_id
    ).resolve()

    if not workspace_path.exists() or not workspace_path.is_dir():
        raise ValueError("Repository workspace does not exist.")

    return str(workspace_path)


def _build_context(matches: list[dict]) -> str:
    """Build readable repository context from search matches."""

    sections = []

    for index, match in enumerate(matches, start=1):
        location = match["path"]

        if match["start_line"] is not None:
            location += f":{match['start_line']}"

            if match["end_line"] is not None:
                location += f"-{match['end_line']}"

        sections.append(
            f"### Relevant Code {index}\n"
            f"File: {location}\n"
            f"Symbol: {match['symbol_name']}\n"
            f"Relevance: {match['relevance_score']:.4f}\n\n"
            f"{match['content']}"
        )

    return "\n\n".join(sections)


def _build_proposal(
    repository_path: str,
    file_path: str,
    proposed_content: str,
) -> ProposedModification:
    """Create a safe modification proposal without changing files."""

    return modification_service.prepare_modification(
        repository_path=repository_path,
        file_path=file_path,
        proposed_content=proposed_content,
    )


def _serialize_proposal(
    proposal: ProposedModification,
) -> dict:
    """Convert a proposal into a JSON-serializable structure."""

    return {
        "repository_path": proposal.repository_path,
        "file_path": proposal.file_path,
        "original_content": proposal.original_content,
        "proposed_content": proposal.proposed_content,
        "diff": proposal.diff,
        "is_new_file": proposal.is_new_file,
    }


def _persist_prepared_modification(
    db: Session | None,
    repository_id: int,
    proposal: ProposedModification,
    *,
    parent_modification_id: int | None = None,
    recovery_attempt: int = 0,
):
    """Persist a prepared proposal when a database session exists."""

    if db is None:
        return None

    from app.models.code_modification import CodeModification

    modification = CodeModification(
        repository_id=repository_id,
        parent_modification_id=parent_modification_id,
        recovery_attempt=recovery_attempt,
        file_path=proposal.file_path,
        status="prepared",
        original_content=proposal.original_content,
        proposed_content=proposal.proposed_content,
        applied_content=None,
        diff=proposal.diff,
        is_new_file=proposal.is_new_file,
        approval_required=True,
    )

    try:
        db.add(modification)
        db.commit()
        db.refresh(modification)
    except Exception:
        db.rollback()
        raise

    return modification


def _prepare_operation(
    db: Session | None,
    repository_id: int,
    file_path: str,
    proposed_content: str,
) -> dict:
    """Prepare a proposal without changing repository files."""

    repository_path = _get_repository_workspace_path(
        db=db,
        repository_id=repository_id,
    )

    proposal = _build_proposal(
        repository_path=repository_path,
        file_path=file_path,
        proposed_content=proposed_content,
    )

    modification = _persist_prepared_modification(
        db=db,
        repository_id=repository_id,
        proposal=proposal,
    )

    result = {
        "operation": "prepare",
        "repository_id": repository_id,
        "proposal": _serialize_proposal(proposal),
    }

    if modification is not None:
        result.update({
            "modification_id": modification.id,
            "status": modification.status,
            "approval_required": modification.approval_required,
            "is_new_file": modification.is_new_file,
        })

    return result


def prepare_code_modification(
    db: Session,
    repository_id: int,
    modification_request: str,
    limit: int = 5,
    file_path: str | None = None,
    proposed_content: str | None = None,
    operation: str = "context",
    original_content: str | None = None,
    applied_content: str | None = None,
    diff: str = "",
    modification_id: int | None = None,
) -> dict:
    """
    AI-accessible repository modification tool.

    Supported operations:

    context:
        Search the repository and retrieve relevant code context.

    prepare:
        Create and persist a modification proposal.

    Applying and rolling back modifications are deliberately excluded.
    They must be performed through separate authenticated user actions.
    """

    if not isinstance(modification_request, str):
        raise ValueError(
            "modification_request must be a string."
        )

    if not modification_request.strip():
        return {
            "repository_id": repository_id,
            "modification_request": modification_request,
            "matches": [],
            "context": "",
        }

    if (
        operation == "context"
        and (
            file_path is not None
            or proposed_content is not None
        )
    ):
        operation = "prepare"

    if operation in {"apply", "rollback"}:
        raise ValueError(
            "The AI agent can only inspect context or prepare a proposal. "
            "Applying and rolling back require an authenticated user action."
        )

    if operation not in {"context", "prepare"}:
        raise ValueError(
            "operation must be one of: context, prepare."
        )

    if operation == "prepare":
        if file_path is None:
            raise ValueError(
                "file_path is required for prepare operation."
            )

        if proposed_content is None:
            raise ValueError(
                "proposed_content is required for prepare operation."
            )

        return _prepare_operation(
            db=db,
            repository_id=repository_id,
            file_path=file_path,
            proposed_content=proposed_content,
        )

    matches = search_code(
        db=db,
        repository_id=repository_id,
        query=modification_request,
        limit=limit,
    )

    return {
        "repository_id": repository_id,
        "modification_request": modification_request,
        "matches": matches,
        "context": _build_context(matches),
    }
