
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.engineering_workflow import (
    EngineeringWorkflow,
    utc_now_naive,
)
from app.models.repository import Repository
from app.models.project import Project


class WorkflowLifecycleService:

    MAX_TASK_ATTEMPTS = 3

    @staticmethod
    def _get_locked_workflow(
        db: Session,
        workflow_id: int,
        user_id: int,
    ) -> EngineeringWorkflow:

        workflow = db.scalar(
            select(EngineeringWorkflow)
            .join(
                Repository,
                EngineeringWorkflow.repository_id
                == Repository.id,
            )
            .join(
                Project,
                Repository.project_id == Project.id,
            )
            .where(
                EngineeringWorkflow.id == workflow_id,
                Project.owner_id == user_id,
            )
            .options(
                selectinload(EngineeringWorkflow.tasks)
            )
            .with_for_update(of=EngineeringWorkflow)
            .execution_options(populate_existing=True)
        )

        if workflow is None:
            raise ValueError("Workflow not found.")

        return workflow

    @staticmethod
    def _get_task(workflow, task_id):

        for task in workflow.tasks:
            if task.task_id == task_id:
                return task

        raise ValueError("Task not found.")

    def approve_workflow(
        self,
        db: Session,
        workflow_id: int,
        user_id: int,
    ) -> EngineeringWorkflow:

        try:
            workflow = self._get_locked_workflow(
                db, workflow_id, user_id
            )

            if workflow.status != "planned":
                raise ValueError(
                    "Only planned workflows can be approved."
                )

            workflow.status = "approved"

            db.commit()

            return workflow

        except Exception:
            db.rollback()
            raise

    @staticmethod
    def get_ready_tasks(workflow):

        if workflow.status not in (
            "approved",
            "running",
        ):
            return []

        if any(
            task.status in (
                "running",
                "awaiting_approval",
            )
            for task in workflow.tasks
        ):
            return []

        completed_ids = {
            task.task_id
            for task in workflow.tasks
            if task.status == "completed"
        }

        return [
            task
            for task in workflow.tasks
            if task.status == "pending"
            and set(task.dependencies).issubset(
                completed_ids
            )
        ]

    def start_task(
        self,
        db: Session,
        workflow_id: int,
        user_id: int,
        task_id: int,
    ):

        try:
            workflow = self._get_locked_workflow(
                db, workflow_id, user_id
            )

            task = self._get_task(workflow, task_id)

            ready_ids = {
                item.task_id
                for item in self.get_ready_tasks(
                    workflow
                )
            }

            if task_id not in ready_ids:
                raise ValueError(
                    "Task is not ready for execution."
                )

            if task.attempts >= self.MAX_TASK_ATTEMPTS:
                raise ValueError(
                    "Task attempt limit reached."
                )

            task.status = "running"
            task.attempts += 1
            task.started_at = utc_now_naive()
            task.completed_at = None
            task.error_message = None

            workflow.status = "running"
            workflow.updated_at = utc_now_naive()

            db.commit()

            return task

        except Exception:
            db.rollback()
            raise

    def finish_task(
        self,
        db: Session,
        workflow_id: int,
        user_id: int,
        task_id: int,
        result: dict,
        outcome: str,
        error_message: str | None = None,
    ):

        allowed_outcomes = {
            "completed",
            "failed",
            "awaiting_approval",
        }

        if outcome not in allowed_outcomes:
            raise ValueError("Invalid task outcome.")

        try:
            workflow = self._get_locked_workflow(
                db, workflow_id, user_id
            )

            task = self._get_task(workflow, task_id)

            if task.status != "running":
                raise ValueError(
                    "Task is not running."
                )

            task.status = outcome
            task.result = result
            task.error_message = error_message

            if outcome == "awaiting_approval":
                workflow.status = "awaiting_approval"

            elif outcome == "failed":
                task.completed_at = utc_now_naive()
                workflow.status = "failed"

            else:
                task.completed_at = utc_now_naive()

                if all(
                    item.status == "completed"
                    for item in workflow.tasks
                ):
                    workflow.status = "completed"
                    workflow.completed_at = (
                        utc_now_naive()
                    )
                else:
                    workflow.status = "running"

            workflow.updated_at = utc_now_naive()

            db.commit()

            return workflow

        except Exception:
            db.rollback()
            raise

    def retry_task(
        self,
        db: Session,
        workflow_id: int,
        user_id: int,
        task_id: int,
    ):

        try:
            workflow = self._get_locked_workflow(
                db, workflow_id, user_id
            )

            task = self._get_task(workflow, task_id)

            if (
                workflow.status != "failed"
                or task.status != "failed"
            ):
                raise ValueError(
                    "Only failed tasks can be retried."
                )

            if task.attempts >= self.MAX_TASK_ATTEMPTS:
                raise ValueError(
                    "Task attempt limit reached."
                )

            task.status = "pending"
            task.error_message = None
            task.result = None
            task.started_at = None
            task.completed_at = None

            workflow.status = "approved"
            workflow.final_report = None
            workflow.completed_at = None
            workflow.updated_at = utc_now_naive()

            db.commit()

            return workflow

        except Exception:
            db.rollback()
            raise
