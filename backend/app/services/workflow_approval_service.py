
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.code_modification import CodeModification
from app.models.engineering_workflow import utc_now_naive

from app.services.workflow_lifecycle_service import (
    WorkflowLifecycleService,
)
from app.services.engineering_report_service import (
    EngineeringReportService,
)

class WorkflowApprovalService:

    MAX_RECOVERY_ATTEMPTS = 2

    def __init__(self):
        self.lifecycle_service = WorkflowLifecycleService()
        self.report_service = EngineeringReportService()

    def _resolve_recovery_chain(
        self,
        db,
        modification,
        repository_id,
    ):
        current = modification
        chain = []
        visited = set()

        if (
            current.parent_modification_id is not None
            or current.recovery_attempt != 0
        ):
            raise ValueError(
                "Invalid root modification."
            )

        while True:

            if current.id in visited:
                raise ValueError(
                    "Circular corrective modification linkage."
                )

            visited.add(current.id)
            chain.append(current)

            if current.repository_id != repository_id:
                raise ValueError(
                    "Invalid recovery repository."
                )

            if current.status != "validation_failed":
                break

            child = db.scalar(
                select(CodeModification)
                .where(
                    CodeModification.parent_modification_id
                    == current.id
                )
                .with_for_update()
                .execution_options(
                    populate_existing=True
                )
            )

            if child is None:
                break

            if (
                child.repository_id != repository_id
                or child.file_path != current.file_path
                or child.recovery_attempt
                != current.recovery_attempt + 1
                or child.recovery_attempt
                > self.MAX_RECOVERY_ATTEMPTS
                or child.is_new_file
                or current.applied_content is None
                or child.original_content
                != current.applied_content
                or current.approved_at is None
                or current.applied_at is None
                or current.rolled_back_at is not None
            ):
                raise ValueError(
                    "Invalid corrective modification linkage."
                )

            current = child

        return current, chain

    @staticmethod
    def _is_validated(modification):

        return (
            modification.status == "validated"
            and modification.approved_at is not None
            and modification.applied_at is not None
            and modification.applied_content is not None
            and modification.rolled_back_at is None
        )

    def reconcile_approval(
        self,
        db: Session,
        workflow_id: int,
        user_id: int,
    ):

        try:

            workflow = (
                self.lifecycle_service._get_locked_workflow(
                    db,
                    workflow_id,
                    user_id,
                )
            )

            if workflow.status != "awaiting_approval":
                raise ValueError(
                    "Workflow is not awaiting approval."
                )

            waiting_tasks = [
                task
                for task in workflow.tasks
                if task.status == "awaiting_approval"
            ]

            if len(waiting_tasks) != 1:
                raise ValueError(
                    "Invalid workflow approval state."
                )

            task = waiting_tasks[0]

            result = dict(task.result or {})

            modification_ids = result.get(
                "modification_ids"
            )

            if (
                not isinstance(modification_ids, list)
                or not modification_ids
                or any(
                    type(item) is not int or item <= 0
                    for item in modification_ids
                )
                or len(set(modification_ids))
                != len(modification_ids)
            ):
                raise ValueError(
                    "Invalid modification references."
                )

            modifications = list(
                db.scalars(
                    select(CodeModification)
                    .where(
                        CodeModification.id.in_(
                            modification_ids
                        ),
                        CodeModification.repository_id
                        == workflow.repository_id,
                    )
                    .order_by(CodeModification.id)
                    .with_for_update()
                    .execution_options(
                        populate_existing=True
                    )
                )
            )

            if len(modifications) != len(modification_ids):
                raise ValueError(
                    "Workflow modification not found."
                )

            effective_modifications = []
            recovery_chains = {}
            modification_statuses = {}
            corrective_modification_ids = []

            for modification in modifications:

                effective, chain = (
                    self._resolve_recovery_chain(
                        db=db,
                        modification=modification,
                        repository_id=workflow.repository_id,
                    )
                )

                effective_modifications.append(
                    effective
                )

                recovery_chains[str(modification.id)] = [
                    {
                        "modification_id": item.id,
                        "status": item.status,
                        "recovery_status": item.recovery_status,
                        "recovery_attempt": (
                            item.recovery_attempt
                        ),
                    }
                    for item in chain
                ]

                for item in chain:

                    modification_statuses[
                        str(item.id)
                    ] = item.status

                    if item.id != modification.id:
                        corrective_modification_ids.append(
                            item.id
                        )

            result["modification_statuses"] = (
                modification_statuses
            )

            result["recovery_chains"] = (
                recovery_chains
            )

            result["corrective_modification_ids"] = (
                sorted(
                    set(corrective_modification_ids)
                )
            )

            result["effective_modification_ids"] = [
                item.id
                for item in effective_modifications
            ]

            result["recovery_attempts"] = max(
                item.recovery_attempt
                for item in effective_modifications
            )

            result["recovery_in_progress"] = any(
                item.recovery_attempt > 0
                and item.status in (
                    "prepared",
                    "applied",
                )
                for item in effective_modifications
            )

            active_recovery = any(
                item.status == "validation_failed"
                and item.recovery_status in (
                    "pending",
                    "generating",
                )
                for item in effective_modifications
            )

            result["recovery_in_progress"] = (
                result["recovery_in_progress"]
                or active_recovery
            )

            failed = any(
                item.status == "rolled_back"
                or (
                    item.status == "validation_failed"
                    and item.recovery_status not in (
                        "pending",
                        "generating",
                    )
                )
                for item in effective_modifications
            )

            validated = all(
                self._is_validated(item)
                for item in effective_modifications
            )

            now = utc_now_naive()

            if failed:

                task.status = "failed"

                task.error_message = (
                    "A workflow modification failed "
                    "validation or was rolled back."
                )

                task.completed_at = now

                workflow.status = "failed"

                result["approval_required"] = False
                result["validation_passed"] = False
                result["recovery_in_progress"] = False

                result["recovery_limit_reached"] = any(
                    item.status == "validation_failed"
                    and item.recovery_attempt
                    >= self.MAX_RECOVERY_ATTEMPTS
                    for item in effective_modifications
                )

            elif validated:

                task.status = "completed"
                task.completed_at = now
                task.error_message = None

                result["approval_required"] = False
                result["validation_passed"] = True
                result["recovery_in_progress"] = False
                result["recovery_limit_reached"] = False

                if all(
                    item.status == "completed"
                    for item in workflow.tasks
                ):

                    workflow.status = "completed"
                    workflow.completed_at = now

                else:

                    workflow.status = "running"

            else:

                result["approval_required"] = any(
                    item.status == "prepared"
                    for item in effective_modifications
                )

                result["validation_passed"] = False
                result["recovery_limit_reached"] = False

            task.result = result
            workflow.updated_at = now

            if workflow.status in (
                "completed",
                "failed",
                "awaiting_approval",
            ):

                workflow.final_report = (
                    self.report_service.build_report(
                        workflow
                    )
                )

            else:

                workflow.final_report = None

            db.commit()

            return workflow

        except Exception:

            db.rollback()

            raise