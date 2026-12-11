
import re

from app.models.repository import Repository

from app.services.repository.workspace_service import (
    RepositoryWorkspaceService,
)
from app.services.security.security_scanner import (
    RepositorySecurityScanner,
)


class WorkflowSecurityService:

    def __init__(self):

        self.workspace_service = (
            RepositoryWorkspaceService()
        )

        self.scanner = RepositorySecurityScanner()

    def scan_repository(
        self,
        db,
        repository_id: int,
    ) -> dict:

        repository = db.get(
            Repository,
            repository_id,
        )

        if repository is None:

            raise ValueError(
                "Repository not found."
            )

        if repository.status != "ready":

            raise ValueError(
                "Repository is not ready."
            )

        workspace_id = repository.workspace_id

        if (
            not isinstance(workspace_id, str)
            or not re.fullmatch(
                r"[a-f0-9]{32}",
                workspace_id,
            )
        ):

            raise ValueError(
                "Invalid repository workspace."
            )

        workspace_path = (
            self.workspace_service
            .get_workspace_path(workspace_id)
            .resolve()
        )

        if (
            not workspace_path.exists()
            or not workspace_path.is_dir()
        ):

            raise ValueError(
                "Repository workspace not found."
            )

        result = self.scanner.scan(
            str(workspace_path)
        )

        return {
            **result,
            "repository_id": repository_id,
        }
