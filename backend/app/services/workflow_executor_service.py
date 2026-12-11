import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.code_modification import CodeModification
from app.models.repository import Repository

from app.services.engineering_workflow_service import (
    EngineeringWorkflowService,
)
from app.services.workflow_lifecycle_service import (
    WorkflowLifecycleService,
)
from app.services.agent_tool_orchestrator import (
    run_agent_tool,
)
from app.services.tools.repository_inspection_tool import (
    inspect_repository,
)
from app.services.tools.test_execution_tool import (
    prepare_test_execution,
)


logger = logging.getLogger("engineos.performance")


def _safe_task_error(error):
    messages = {
        "Gemini API daily quota exhausted.":
            "AI provider daily quota exhausted. Retry after quota resets.",
        "Gemini service temporarily unavailable after bounded retries.":
            "AI provider temporarily unavailable. Retry the failed task.",
        "Gemini could not complete the AI request.":
            "AI provider could not complete the request.",
        "Gemini returned an empty response.":
            "AI provider returned an empty response.",
    }

    if isinstance(error, RuntimeError):
        return messages.get(
            str(error),
            "Engineering task execution failed."
        )

    return "Engineering task execution failed."


class WorkflowExecutorService:

    MAX_TASKS_PER_RUN = 30

    def __init__(self):

        self.workflow_service = (
            EngineeringWorkflowService()
        )

        self.lifecycle_service = (
            WorkflowLifecycleService()
        )

    def _prepare_implementation(
        self,
        db: Session,
        workflow,
        task,
    ) -> tuple[str, dict]:

        repository_id = workflow.repository_id

        existing_ids = set(
            db.scalars(
                select(CodeModification.id).where(
                    CodeModification.repository_id
                    == repository_id
                )
            )
        )

        request = (
            "Prepare a code modification proposal for "
            "the following engineering task.\n\n"
            f"Workflow objective: {workflow.objective}\n"
            f"Task title: {task.title}\n"
            f"Task description: {task.description}\n"
            f"Acceptance criteria: {task.acceptance_criteria}\n\n"
            "Inspect relevant repository files first. "
            "Prepare the necessary code changes. "
            "Never apply or roll back modifications. "
            "All changes require explicit user approval."
        )

        agent_result = run_agent_tool(
            db=db,
            repository_id=repository_id,
            user_request=request,
        )

        modification_ids = []

        for step in agent_result.get("steps", []):

            if step.get("tool_name") != (
                "prepare_code_modification"
            ):
                continue

            result = step.get("result")

            if not isinstance(result, dict):
                continue

            modification_id = result.get(
                "modification_id"
            )

            if type(modification_id) is not int:
                continue

            if modification_id in existing_ids:
                continue

            modification = db.scalar(
                select(CodeModification).where(
                    CodeModification.id
                    == modification_id,
                    CodeModification.repository_id
                    == repository_id,
                    CodeModification.status
                    == "prepared",
                    CodeModification.approval_required
                    .is_(True),
                )
            )

            if (
                modification is not None
                and modification.original_content != modification.proposed_content
                and bool(modification.diff)
                and modification_id
                not in modification_ids
            ):
                modification_ids.append(
                    modification_id
                )

        if not modification_ids:

            return "failed", {
                "message": (
                    "No valid persisted modification "
                    "proposal was prepared."
                ),
            }

        return "awaiting_approval", {
            "modification_ids": modification_ids,
            "approval_required": True,
            "message": (
                "Code proposals are ready for "
                "human review and approval."
            ),
        }

    def _execute_task(
        self,
        db: Session,
        workflow,
        task,
    ) -> tuple[str, dict]:

        repository_id = workflow.repository_id

        if task.stage == "repository_analysis":

            result = inspect_repository(
                db=db,
                repository_id=repository_id,
            )

            if not result.get("exists"):
                return "failed", result

            if not result.get("file_count"):
                return "failed", {
                    **result,
                    "message": (
                        "No indexed repository files "
                        "were found."
                    ),
                }

            return "completed", result

        if task.stage in (
            "implementation",
            "debugging",
            "test_generation",
        ):

            return self._prepare_implementation(
                db=db,
                workflow=workflow,
                task=task,
            )

        if task.stage == "testing":

            result = prepare_test_execution(
                db=db,
                repository_id=repository_id,
            )

            passed = (
                result.get("passed") is True
                and result.get("exit_code") == 0
                and result.get("timed_out") is False
            )

            return (
                "completed" if passed else "failed",
                result,
            )

        return "failed", {
            "message": (
                f"Execution handler for stage "
                f"'{task.stage}' is not configured."
            ),
        }

    def execute_next_task(
        self,
        db: Session,
        workflow_id: int,
        user_id: int,
    ):

        workflow = self.workflow_service.get_workflow(
            db=db,
            workflow_id=workflow_id,
            user_id=user_id,
        )

        if workflow.status == "planned":

            raise ValueError(
                "Workflow must be approved before execution."
            )

        ready_tasks = (
            self.lifecycle_service.get_ready_tasks(
                workflow
            )
        )

        if not ready_tasks:
            return workflow

        repository = db.get(
            Repository,
            workflow.repository_id,
        )

        if (
            repository is None
            or repository.status != "ready"
        ):

            raise ValueError(
                "Repository is not ready."
            )

        task_id = ready_tasks[0].task_id

        task = self.lifecycle_service.start_task(
            db=db,
            workflow_id=workflow_id,
            user_id=user_id,
            task_id=task_id,
        )

        try:

            outcome, result = self._execute_task(
                db=db,
                workflow=workflow,
                task=task,
            )

        except Exception as error:

            db.rollback()

            logger.warning(
                "Workflow %s task %s failed; type=%s",
                workflow_id,
                task_id,
                type(error).__name__,
            )

            outcome = "failed"

            result = {
                "message": _safe_task_error(error),
            }

        error_message = None

        if outcome == "failed":

            error_message = result.get(
                "message",
                "Engineering task did not pass validation.",
            )

        return self.lifecycle_service.finish_task(
            db=db,
            workflow_id=workflow_id,
            user_id=user_id,
            task_id=task_id,
            result=result,
            outcome=outcome,
            error_message=error_message,
        )

    def execute_workflow(
        self,
        db: Session,
        workflow_id: int,
        user_id: int,
    ):

        for _ in range(self.MAX_TASKS_PER_RUN):

            workflow = self.execute_next_task(
                db=db,
                workflow_id=workflow_id,
                user_id=user_id,
            )

            if workflow.status in (
                "completed",
                "failed",
                "awaiting_approval",
            ):
                return workflow

            if not self.lifecycle_service.get_ready_tasks(
                workflow
            ):
                return workflow

        return self.workflow_service.get_workflow(
            db=db,
            workflow_id=workflow_id,
            user_id=user_id,
        )
