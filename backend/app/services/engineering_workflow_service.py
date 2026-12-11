
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.engineering_workflow import (
    EngineeringWorkflow,
    EngineeringWorkflowTask,
)
from app.models.project import Project
from app.models.repository import Repository
from app.services.engineering_planning_service import (
    EngineeringPlanningService,
)


class EngineeringWorkflowService:

    def __init__(self, planning_service=None):
        self.planning_service = (
            planning_service
            if planning_service is not None
            else EngineeringPlanningService()
        )

    @staticmethod
    def get_owned_repository(
        db: Session,
        repository_id: int,
        user_id: int,
    ) -> Repository:

        repository = db.scalar(
            select(Repository)
            .join(Project)
            .where(
                Repository.id == repository_id,
                Project.owner_id == user_id,
            )
        )

        if repository is None:
            raise ValueError("Repository not found.")

        return repository

    def create_workflow(
        self,
        db: Session,
        repository_id: int,
        user_id: int,
        requirement: str,
    ) -> EngineeringWorkflow:

        repository = self.get_owned_repository(
            db=db,
            repository_id=repository_id,
            user_id=user_id,
        )

        if repository.status != "ready":
            raise ValueError("Repository is not ready.")

        repository_context = (
            f"Repository: {repository.name}\n"
            f"Language: {repository.language}\n"
            f"Branch: {repository.default_branch}"
        )

        plan = self.planning_service.create_plan(
            requirement=requirement,
            repository_context=repository_context,
        )

        workflow = EngineeringWorkflow(
            repository_id=repository.id,
            requirement=requirement.strip(),
            objective=plan["objective"],
            status="planned",
            plan=plan,
        )

        for position, task in enumerate(
            plan["tasks"],
            start=1,
        ):
            workflow.tasks.append(
                EngineeringWorkflowTask(
                    task_id=task["task_id"],
                    position=position,
                    title=task["title"],
                    description=task["description"],
                    stage=task["stage"],
                    status="pending",
                    dependencies=task["dependencies"],
                    acceptance_criteria=task[
                        "acceptance_criteria"
                    ],
                    attempts=0,
                )
            )

        try:
            db.add(workflow)
            db.flush()
            workflow_id = workflow.id
            db.commit()

        except Exception:
            db.rollback()
            raise

        return self.get_workflow(
            db=db,
            workflow_id=workflow_id,
            user_id=user_id,
        )

    def get_workflow(
        self,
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
            .options(
                selectinload(EngineeringWorkflow.tasks)
            )
            .where(
                EngineeringWorkflow.id == workflow_id,
                Project.owner_id == user_id,
            )
        )

        if workflow is None:
            raise ValueError("Workflow not found.")

        return workflow

    def list_workflows(
        self,
        db: Session,
        repository_id: int,
        user_id: int,
    ) -> list[EngineeringWorkflow]:

        self.get_owned_repository(
            db=db,
            repository_id=repository_id,
            user_id=user_id,
        )

        return list(
            db.scalars(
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
                .options(
                    selectinload(
                        EngineeringWorkflow.tasks
                    )
                )
                .where(
                    EngineeringWorkflow.repository_id
                    == repository_id,
                    Project.owner_id == user_id,
                )
                .order_by(
                    EngineeringWorkflow.id.desc()
                )
            )
        )

    @staticmethod
    def serialize_workflow(
        workflow: EngineeringWorkflow,
    ) -> dict:

        total_tasks = len(workflow.tasks)

        completed_tasks = sum(
            task.status == "completed"
            for task in workflow.tasks
        )

        progress = (
            round(completed_tasks / total_tasks * 100, 2)
            if total_tasks
            else 0
        )

        return {
            "workflow_id": workflow.id,
            "repository_id": workflow.repository_id,
            "requirement": workflow.requirement,
            "objective": workflow.objective,
            "status": workflow.status,
            "plan": workflow.plan,
            "approval_required": (
                workflow.status == "planned"
            ),
            "progress": progress,
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "final_report": workflow.final_report,
            "created_at": workflow.created_at,
            "updated_at": workflow.updated_at,
            "completed_at": workflow.completed_at,
            "tasks": [
                {
                    "task_id": task.task_id,
                    "position": task.position,
                    "title": task.title,
                    "description": task.description,
                    "stage": task.stage,
                    "status": task.status,
                    "dependencies": task.dependencies,
                    "acceptance_criteria": (
                        task.acceptance_criteria
                    ),
                    "attempts": task.attempts,
                    "result": task.result,
                    "error_message": task.error_message,
                    "started_at": task.started_at,
                    "completed_at": task.completed_at,
                }
                for task in workflow.tasks
            ],
        }
