
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models.user import User

from app.services.engineering_workflow_service import (
    EngineeringWorkflowService,
)
from app.services.workflow_lifecycle_service import (
    WorkflowLifecycleService,
)
from app.services.workflow_reporting_executor import (
    WorkflowReportingExecutor,
)
from app.services.workflow_approval_service import (
    WorkflowApprovalService,
)


router = APIRouter(
    prefix="/engineering-workflows",
    tags=["Engineering Workflows"],
)

workflow_service = EngineeringWorkflowService()
lifecycle_service = WorkflowLifecycleService()
executor_service = WorkflowReportingExecutor()
approval_service = WorkflowApprovalService()


class WorkflowCreateRequest(BaseModel):

    requirement: str = Field(
        min_length=1,
        max_length=12000,
    )


def _handle_workflow_error(
    db: Session,
    exc: Exception,
):

    db.rollback()

    if isinstance(exc, ValueError):

        message = str(exc)

        if message in (
            "Workflow not found.",
            "Repository not found.",
            "Task not found.",
            "Workflow modification not found.",
        ):

            raise HTTPException(
                status_code=404,
                detail=message,
            ) from exc

        allowed_messages = {
            "Repository is not ready.",
            "Workflow must be approved before execution.",
            "Only planned workflows can be approved.",
            "Workflow is not awaiting approval.",
            "Invalid workflow approval state.",
            "Invalid modification references.",
            "Task is not ready for execution.",
            "Task attempt limit reached.",
            "Only failed tasks can be retried.",
        }

        if message in allowed_messages:

            raise HTTPException(
                status_code=409,
                detail=message,
            ) from exc

        raise HTTPException(
            status_code=409,
            detail="Invalid workflow operation.",
        ) from exc

    raise HTTPException(
        status_code=503,
        detail="Workflow operation could not be completed.",
    ) from exc


@router.post(
    "/repository/{repository_id}",
    status_code=status.HTTP_201_CREATED,
)
def create_workflow(
    repository_id: int,
    request: WorkflowCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    if not request.requirement.strip():

        raise HTTPException(
            status_code=400,
            detail="Requirement cannot be empty.",
        )

    try:

        workflow = workflow_service.create_workflow(
            db=db,
            repository_id=repository_id,
            user_id=current_user.id,
            requirement=request.requirement,
        )

        return workflow_service.serialize_workflow(
            workflow
        )

    except ValueError as exc:

        db.rollback()

        if str(exc) == "Repository not found.":

            raise HTTPException(
                status_code=404,
                detail="Repository not found.",
            ) from exc

        if str(exc) == "Repository is not ready.":

            raise HTTPException(
                status_code=409,
                detail="Repository is not ready.",
            ) from exc

        raise HTTPException(
            status_code=502,
            detail="Unable to generate a valid engineering plan.",
        ) from exc

    except Exception as exc:

        db.rollback()

        raise HTTPException(
            status_code=503,
            detail="Engineering planning is currently unavailable.",
        ) from exc


@router.get("/repository/{repository_id}")
def list_workflows(
    repository_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        workflows = workflow_service.list_workflows(
            db=db,
            repository_id=repository_id,
            user_id=current_user.id,
        )

        return [
            workflow_service.serialize_workflow(workflow)
            for workflow in workflows
        ]

    except Exception as exc:

        _handle_workflow_error(db, exc)


@router.get("/{workflow_id}")
def get_workflow(
    workflow_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        workflow = workflow_service.get_workflow(
            db=db,
            workflow_id=workflow_id,
            user_id=current_user.id,
        )

        return workflow_service.serialize_workflow(
            workflow
        )

    except Exception as exc:

        _handle_workflow_error(db, exc)


@router.post("/{workflow_id}/approve")
def approve_workflow(
    workflow_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        workflow = lifecycle_service.approve_workflow(
            db=db,
            workflow_id=workflow_id,
            user_id=current_user.id,
        )

        return workflow_service.serialize_workflow(
            workflow
        )

    except Exception as exc:

        _handle_workflow_error(db, exc)


@router.post("/{workflow_id}/execute-next")
def execute_next_task(
    workflow_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        workflow = executor_service.execute_next_task(
            db=db,
            workflow_id=workflow_id,
            user_id=current_user.id,
        )

        return workflow_service.serialize_workflow(
            workflow
        )

    except Exception as exc:

        _handle_workflow_error(db, exc)


@router.post("/{workflow_id}/execute")
def execute_workflow(
    workflow_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        workflow = executor_service.execute_workflow(
            db=db,
            workflow_id=workflow_id,
            user_id=current_user.id,
        )

        return workflow_service.serialize_workflow(
            workflow
        )

    except Exception as exc:

        _handle_workflow_error(db, exc)


@router.post("/{workflow_id}/reconcile")
def reconcile_workflow(
    workflow_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        workflow = approval_service.reconcile_approval(
            db=db,
            workflow_id=workflow_id,
            user_id=current_user.id,
        )

        return workflow_service.serialize_workflow(
            workflow
        )

    except Exception as exc:

        _handle_workflow_error(db, exc)


@router.post("/{workflow_id}/resume")
def resume_workflow(
    workflow_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        workflow = workflow_service.get_workflow(
            db=db,
            workflow_id=workflow_id,
            user_id=current_user.id,
        )

        if workflow.status == "awaiting_approval":

            workflow = approval_service.reconcile_approval(
                db=db,
                workflow_id=workflow_id,
                user_id=current_user.id,
            )

        if workflow.status in (
            "approved",
            "running",
        ):

            workflow = executor_service.execute_workflow(
                db=db,
                workflow_id=workflow_id,
                user_id=current_user.id,
            )

        return workflow_service.serialize_workflow(
            workflow
        )

    except Exception as exc:

        _handle_workflow_error(db, exc)


@router.post(
    "/{workflow_id}/tasks/{task_id}/retry"
)
def retry_workflow_task(
    workflow_id: int,
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        workflow = lifecycle_service.retry_task(
            db=db,
            workflow_id=workflow_id,
            user_id=current_user.id,
            task_id=task_id,
        )

        return workflow_service.serialize_workflow(
            workflow
        )

    except Exception as exc:

        _handle_workflow_error(db, exc)
