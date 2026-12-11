from sqlalchemy.orm import Session

from app.services.conversation_service import get_conversation_messages


MAX_CONTEXT_CHARS = 16000
MAX_MESSAGE_CHARS = 4000
MAX_HISTORY_MESSAGES = 30


def build_conversation_context(
    db: Session,
    conversation_id: int,
    user_id: int,
    max_messages: int = 10,
) -> str:
    """
    Build a compact conversation history for the agent.
    """

    messages = get_conversation_messages(
        db=db,
        conversation_id=conversation_id,
        user_id=user_id,
    )

    if not messages:
        return ""

    if type(max_messages) is not int or max_messages <= 0:
        return ""

    limit = min(max_messages, MAX_HISTORY_MESSAGES)
    recent_messages = messages[-limit:]

    sections = []
    remaining = MAX_CONTEXT_CHARS

    for message in reversed(recent_messages):
        role = message.role.strip().lower()
        content = message.content.strip()

        if role not in {"user", "assistant"}:
            continue

        if not content:
            continue

        if len(content) > MAX_MESSAGE_CHARS:
            marker = "\\n[Earlier content truncated]\\n"
            available = MAX_MESSAGE_CHARS - len(marker)
            head = available // 2
            tail = available - head
            content = content[:head] + marker + content[-tail:]

        section = f"{role.upper()}: {content}"

        if len(section) + 1 > remaining:
            break

        sections.append(section)
        remaining -= len(section) + 1

    return "\n".join(reversed(sections))