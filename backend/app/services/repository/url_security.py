
import re
from urllib.parse import urlsplit

ALLOWED_REPOSITORY_HOSTS = frozenset({
    "github.com",
    "gitlab.com",
    "bitbucket.org",
})

def validate_repository_url(url: str) -> str:
    try:
        parsed = urlsplit(url)

        if parsed.scheme.lower() != "https":
            raise ValueError("Repository URL must use HTTPS.")

        if parsed.hostname not in ALLOWED_REPOSITORY_HOSTS:
            raise ValueError("Repository host is not supported.")

        if parsed.username is not None or parsed.password is not None:
            raise ValueError("Repository credentials are not allowed.")

        if parsed.port not in (None, 443):
            raise ValueError("Custom repository ports are not allowed.")

        if parsed.query or parsed.fragment:
            raise ValueError("Repository query strings and fragments are not allowed.")

        if not re.fullmatch(
            r"/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+/?",
            parsed.path,
        ):
            raise ValueError("Invalid repository path.")

        segments = parsed.path.strip("/").split("/")

        if any(segment in {".", ".."} for segment in segments):
            raise ValueError("Unsafe repository path.")

        return url

    except ValueError:
        raise

    except Exception as exc:
        raise ValueError("Invalid repository URL.") from exc
