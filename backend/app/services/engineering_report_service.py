
from datetime import datetime, timezone

class EngineeringReportService:

    @staticmethod
    def build_report(workflow) -> dict:

        tasks = list(workflow.tasks)

        completed = [
            task for task in tasks
            if task.status == "completed"
        ]

        failed = [
            task for task in tasks
            if task.status == "failed"
        ]

        pending = [
            task for task in tasks
            if task.status not in (
                "completed",
                "failed",
            )
        ]

        task_reports = []
        security_findings = []
        test_results = []

        modification_ids = set()
        root_modification_ids = set()
        corrective_modification_ids = set()
        effective_modification_ids = set()

        recovery_reports = []

        for task in tasks:

            result = task.result or {}

            task_reports.append({
                "task_id": task.task_id,
                "title": task.title,
                "stage": task.stage,
                "status": task.status,
                "attempts": task.attempts,
                "error_message": task.error_message,
            })

            if task.stage == "security":

                security_findings.extend(
                    result.get("findings", [])
                )

            if (
                task.stage == "testing"
                and task.status in ("completed", "failed")
                and type(result.get("passed")) is bool
                and type(result.get("exit_code")) is int
                and type(result.get("timed_out")) is bool
            ):

                test_results.append({
                    "task_id": task.task_id,
                    "status": task.status,
                    "passed": result.get("passed"),
                    "exit_code": result.get(
                        "exit_code"
                    ),
                    "timed_out": result.get(
                        "timed_out"
                    ),
                })

            for modification_id in result.get(
                "modification_ids", []
            ):

                if type(modification_id) is int:

                    root_modification_ids.add(
                        modification_id
                    )

                    modification_ids.add(
                        modification_id
                    )

            for modification_id in result.get(
                "corrective_modification_ids", []
            ):

                if type(modification_id) is int:

                    corrective_modification_ids.add(
                        modification_id
                    )

                    modification_ids.add(
                        modification_id
                    )

            for modification_id in result.get(
                "effective_modification_ids", []
            ):

                if type(modification_id) is int:

                    effective_modification_ids.add(
                        modification_id
                    )

                    modification_ids.add(
                        modification_id
                    )

            if result.get("recovery_chains"):

                recovery_reports.append({
                    "task_id": task.task_id,
                    "recovery_chains": result.get(
                        "recovery_chains", {}
                    ),
                    "recovery_attempts": result.get(
                        "recovery_attempts", 0
                    ),
                    "recovery_in_progress": result.get(
                        "recovery_in_progress", False
                    ),
                    "recovery_limit_reached": result.get(
                        "recovery_limit_reached", False
                    ),
                    "approval_required": result.get(
                        "approval_required", False
                    ),
                    "validation_passed": result.get(
                        "validation_passed", False
                    ),
                })

        total_tasks = len(tasks)

        progress = (
            round(len(completed) / total_tasks * 100)
            if total_tasks
            else 0
        )

        return {
            "workflow_id": workflow.id,
            "repository_id": workflow.repository_id,
            "objective": workflow.objective,
            "requirement": workflow.requirement,
            "status": workflow.status,
            "generated_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "progress": progress,
            "total_tasks": total_tasks,
            "completed_tasks": len(completed),
            "failed_tasks": len(failed),
            "pending_tasks": len(pending),
            "tasks": task_reports,

            "modification_ids": sorted(
                modification_ids
            ),

            "root_modification_ids": sorted(
                root_modification_ids
            ),

            "corrective_modification_ids": sorted(
                corrective_modification_ids
            ),

            "effective_modification_ids": sorted(
                effective_modification_ids
            ),

            "corrective_modification_count": len(
                corrective_modification_ids
            ),

            "recovery_reports": recovery_reports,

            "recovery_in_progress": any(
                report["recovery_in_progress"]
                for report in recovery_reports
            ),

            "recovery_limit_reached": any(
                report["recovery_limit_reached"]
                for report in recovery_reports
            ),

            "test_results": test_results,

            "security_findings": security_findings,

            "security_finding_count": len(
                security_findings
            ),

            "limitations": [
                "Report reflects recorded task results.",
                "Completed tasks do not guarantee "
                "all requirements are satisfied.",
                "Security findings require review.",
                "Zero recorded findings do not establish "
                "that a repository is secure.",
                "Test results include only recorded "
                "sandbox execution outcomes.",
                "Missing test results do not "
                "indicate successful testing.",
                "Corrective proposals require explicit "
                "human approval before application.",
                "Recovery information reflects the "
                "latest recorded reconciliation.",
                "Retried tasks may replace earlier "
                "task results.",
            ],
        }