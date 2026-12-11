from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.conversation import (
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationMessageResponse,
    ConversationResponse,
)
from app.services.conversation_service import (
    add_message,
    create_conversation,
    get_conversation,
)


router = APIRouter(
    prefix="/conversations",
    tags=["Conversations"],
)


@router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_new_conversation(
    conversation_data: ConversationCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if conversation_data.repository_id is not None:
        from sqlalchemy import select

        from app.models.project import Project
        from app.models.repository import Repository

        repository = db.scalar(
            select(Repository)
            .join(Project)
            .where(
                Repository.id
                == conversation_data.repository_id,
                Project.owner_id == current_user.id,
            )
        )

        if repository is None:
            raise HTTPException(
                status_code=404,
                detail="Repository not found.",
            )

    conversation = create_conversation(
        db=db,
        user_id=current_user.id,
        repository_id=conversation_data.repository_id,
        title=conversation_data.title,
    )

    return conversation


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetailResponse,
)
def get_existing_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conversation = get_conversation(
        db=db,
        conversation_id=conversation_id,
        user_id=current_user.id,
    )

    if not conversation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    return conversation


@router.post(
    "/{conversation_id}/messages",
    response_model=ConversationMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation_message(
    conversation_id: int,
    role: str,
    content: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conversation = get_conversation(
        db=db,
        conversation_id=conversation_id,
        user_id=current_user.id,
    )

    if not conversation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    if role != "user":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Clients may only submit user messages.",
        )

    if len(content) > 20000:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message content exceeds the allowed length.",
        )

    if not content.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message content cannot be empty.",
        )

    message = add_message(
        db=db,
        conversation_id=conversation_id,
        role=role,
        content=content,
    )

    return message



@router.get(
    "/repository/{repository_id}",
    response_model=list[ConversationResponse],
)
def list_repository_conversations(
    repository_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from sqlalchemy import select

    from app.models.conversation import Conversation
    from app.models.project import Project
    from app.models.repository import Repository

    repository = db.scalar(
        select(Repository)
        .join(Project)
        .where(
            Repository.id == repository_id,
            Project.owner_id == current_user.id,
        )
    )

    if repository is None:
        raise HTTPException(
            status_code=404,
            detail="Repository not found.",
        )

    conversations = db.scalars(
        select(Conversation)
        .where(
            Conversation.repository_id == repository_id,
            Conversation.user_id == current_user.id,
        )
        .order_by(
            Conversation.updated_at.desc(),
            Conversation.id.desc(),
        )
    ).all()

    return list(conversations)
