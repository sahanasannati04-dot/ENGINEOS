
from app.services.workflow_executor_service import (
    WorkflowExecutorService,
)
from app.services.workflow_security_service import (
    WorkflowSecurityService,
)
from app.services.engineering_report_service import (
    EngineeringReportService,
)


class WorkflowReportingExecutor(
    WorkflowExecutorService
):

    def __init__(self):

        super().__init__()

        self.security_service = (
            WorkflowSecurityService()
        )

        self.report_service = (
            EngineeringReportService()
        )

    def _execute_task(
        self,
        db,
        workflow,
        task,
    ):

        if task.stage == "security":

            result = (
                self.security_service.scan_repository(
                    db=db,
                    repository_id=workflow.repository_id,
                )
            )

            if (
                result.get("status") != "completed"
                or result.get("scanned_files", 0) <= 0
                or result.get("truncated") is True
                or result.get("skipped_files", 0) > 0
            ):

                return "failed", {
                    **result,
                    "message": (
                        "Security scan was incomplete."
                    ),
                }

            return "completed", result

        if task.stage == "documentation":

            report = self.report_service.build_report(
                workflow
            )

            return "completed", {
                "documentation_type": (
                    "engineering_execution_summary"
                ),
                "report": report,
                "repository_files_modified": False,
                "message": (
                    "Engineering execution summary "
                    "generated from recorded evidence."
                ),
            }

        return super()._execute_task(
            db=db,
            workflow=workflow,
            task=task,
        )

    def persist_report(
        self,
        db,
        workflow_id,
        user_id,
    ):

        try:

            workflow = (
                self.lifecycle_service._get_locked_workflow(
                    db,
                    workflow_id,
                    user_id,
                )
            )

            if workflow.status not in (
                "completed",
                "failed",
                "awaiting_approval",
            ):

                db.commit()

                return workflow

            workflow.final_report = (
                self.report_service.build_report(
                    workflow
                )
            )

            db.commit()

            return workflow

        except Exception:

            db.rollback()
            raise

    def execute_next_task(
        self,
        db,
        workflow_id,
        user_id,
    ):

        workflow = super().execute_next_task(
            db=db,
            workflow_id=workflow_id,
            user_id=user_id,
        )

        if workflow.status in (
            "completed",
            "failed",
            "awaiting_approval",
        ):

            return self.persist_report(
                db=db,
                workflow_id=workflow_id,
                user_id=user_id,
            )

        return workflow
