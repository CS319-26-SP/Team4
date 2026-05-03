from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy import select, func, cast, Integer
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel, field_validator
from typing import Optional
from uuid import UUID
from datetime import datetime, timezone

from app.core.db import get_db_session
from app.core.dependencies import get_current_user
from app.api.v1.labs.dependencies import get_active_lab, get_current_director_lab
from app.models.user import User
from app.models.paper import Paper
from app.models.assignment import Assignment
from app.models.review import Review
from app.models.evaluation import EvaluationQuestion, ReviewerEvaluation
from app.models.lab import Lab, LabDirector, LabMember

router = APIRouter()


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class QuestionOut(BaseModel):
    question_id: UUID
    question_text: str
    max_score: int
    display_order: int
    lab_id: Optional[UUID] = None

    model_config = {"from_attributes": True}

class QuestionCreate(BaseModel):
    question_text: str
    max_score: int = 5

    class Config:
        from_attributes = True


class EvaluationCreate(BaseModel):
    reviewer_id: UUID
    scores: list[int]           # one score per question, in display_order
    comments: Optional[str] = None
    do_not_work_again: bool = False   # formal "I do not want this reviewer again"

    @field_validator("scores")
    @classmethod
    def scores_must_be_positive(cls, v: list[int]) -> list[int]:
        """Validate that the scores list is non-empty and all values are at least 1.

        Called automatically by Pydantic when an :class:`EvaluationCreate`
        instance is constructed.  Per-question upper-bound validation (against
        each question's ``max_score``) is performed separately in the route
        handler after the questions are resolved from the database.

        Args:
            v: The raw list of integer scores provided in the request payload.

        Returns:
            The unchanged list of scores if validation passes.

        Raises:
            ValueError: If the list is empty, or if any score is less than 1.
        """
        if not v:
            raise ValueError("scores must not be empty")
        if any(s < 1 for s in v):
            raise ValueError("each score must be at least 1")
        return v


class EvaluationOut(BaseModel):
    evaluation_id: UUID
    paper_id: UUID
    author_id: UUID
    reviewer_id: UUID
    scores: list[int]
    average_score: float
    comments: Optional[str] = None
    do_not_work_again: bool = False
    submitted_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ReviewerToEvaluate(BaseModel):
    reviewer_id: UUID
    reviewer_name: str      # actual reviewer display name
    masked_name: str        # "Reviewer 1", "Reviewer 2", … kept for compat
    already_evaluated: bool = False


class ReviewerEvaluationSummary(BaseModel):
    reviewer_id: UUID
    reviewer_name: Optional[str] = None
    reviewer_email: Optional[str] = None
    evaluation_count: int
    overall_average: float
    do_not_work_again_count: int


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _require_paper_author(paper_id: UUID, user_id: UUID, db: AsyncSession) -> Paper:
    """Ensure the given user is an author of the specified paper.

    Fetches the paper from the database and checks whether ``user_id`` appears
    in ``Paper.author_ids``.  Raises appropriate HTTP errors if the paper is
    missing or the user is not an author.

    Args:
        paper_id: UUID of the paper to look up.
        user_id: UUID of the user whose authorship is being verified.
        db: An async SQLAlchemy session used to query the database.

    Returns:
        The :class:`~app.models.paper.Paper` ORM object if the user is a
        confirmed author.

    Raises:
        HTTPException: 404 if the paper does not exist.
        HTTPException: 403 if the user is not listed as an author of the paper.
    """
    result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
    paper = result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if user_id not in (paper.author_ids or []):
        raise HTTPException(status_code=403, detail="Only authors of this paper can access its evaluations")
    return paper


async def _require_lab_director(user_id: UUID, db: AsyncSession) -> list:
    """Ensure the given user is a director of at least one lab.

    Queries the :class:`~app.models.lab.LabDirector` table and collects all
    lab IDs the user directs.  Raises a 403 if the user holds no director
    roles.

    Args:
        user_id: UUID of the user whose director status is being verified.
        db: An async SQLAlchemy session used to query the database.

    Returns:
        A list of :class:`~uuid.UUID` values representing the IDs of every lab
        the user currently directs.

    Raises:
        HTTPException: 403 if the user is not a director of any lab.
    """
    result = await db.execute(
        select(LabDirector.lab_id).where(LabDirector.user_id == user_id)
    )
    lab_ids = [row[0] for row in result.all()]
    if not lab_ids:
        raise HTTPException(status_code=403, detail="Only lab coordinators can access this resource")
    return lab_ids


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/evaluation-questions", response_model=list[QuestionOut])
async def list_evaluation_questions(
    x_lab_id: Optional[UUID] = Header(default=None, alias="x-lab-id"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Return the evaluation questions applicable to the active lab.

    When an ``X-Lab-Id`` header is present the endpoint returns questions
    scoped to that lab.  If no lab-specific questions exist yet, it
    bootstraps them by copying the global default set into the lab's own
    isolated question bank — ensuring that subsequent edits to one lab's
    questions never affect another lab.

    When no lab context is provided (e.g. admin or lab-less scenarios), the
    global default questions are returned directly.

    Args:
        x_lab_id: Optional lab UUID read from the ``X-Lab-Id`` request header.
        current_user: The authenticated user, injected by
            :func:`~app.core.dependencies.get_current_user`.
        db: An async SQLAlchemy session, injected by
            :func:`~app.core.db.get_db_session`.

    Returns:
        A list of :class:`QuestionOut` objects ordered by ``display_order``.
    """
    if x_lab_id:
        lab_qs = (await db.execute(
            select(EvaluationQuestion)
            .where(EvaluationQuestion.lab_id == x_lab_id)
            .order_by(EvaluationQuestion.display_order)
        )).scalars().all()

        if lab_qs:
            return lab_qs

        # Bootstrap: copy global defaults into this lab's own set
        globals_ = (await db.execute(
            select(EvaluationQuestion)
            .where(EvaluationQuestion.lab_id.is_(None))
            .order_by(EvaluationQuestion.display_order)
        )).scalars().all()

        for g in globals_:
            db.add(EvaluationQuestion(
                question_text=g.question_text,
                max_score=g.max_score,
                display_order=g.display_order,
                lab_id=x_lab_id,
            ))
        await db.commit()

        lab_qs = (await db.execute(
            select(EvaluationQuestion)
            .where(EvaluationQuestion.lab_id == x_lab_id)
            .order_by(EvaluationQuestion.display_order)
        )).scalars().all()
        return lab_qs

    # No lab context — return global defaults (admin or lab-less scenarios)
    result = await db.execute(
        select(EvaluationQuestion)
        .where(EvaluationQuestion.lab_id.is_(None))
        .order_by(EvaluationQuestion.display_order)
    )
    return result.scalars().all()


# ---------------------------------------------------------------------------
# Coordinator: manage lab-specific evaluation questions
# ---------------------------------------------------------------------------

@router.get("/labs/evaluation-questions", response_model=list[QuestionOut])
async def get_lab_evaluation_questions(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Return this lab's custom evaluation questions (Lab Coordinator only).

    On first call for a new lab the global default question set is copied into
    a lab-specific set, guaranteeing that every subsequent ``DELETE`` and
    ``POST`` can always locate questions by ``(question_id, lab_id)`` without
    touching the shared globals.

    Args:
        lab: The lab whose questions are requested, resolved from the current
            director context by
            :func:`~app.api.v1.labs.dependencies.get_current_director_lab`.
        db: An async SQLAlchemy session, injected by
            :func:`~app.core.db.get_db_session`.

    Returns:
        A list of :class:`QuestionOut` objects ordered by ``display_order``.

    Raises:
        HTTPException: 403 if the caller is not a director of the active lab.
    """
    lab_qs = (await db.execute(
        select(EvaluationQuestion)
        .where(EvaluationQuestion.lab_id == lab.lab_id)
        .order_by(EvaluationQuestion.display_order)
    )).scalars().all()

    if lab_qs:
        return lab_qs

    # First visit: copy global defaults into this lab's own set
    globals_ = (await db.execute(
        select(EvaluationQuestion)
        .where(EvaluationQuestion.lab_id.is_(None))
        .order_by(EvaluationQuestion.display_order)
    )).scalars().all()

    for g in globals_:
        db.add(EvaluationQuestion(
            question_text=g.question_text,
            max_score=g.max_score,
            display_order=g.display_order,
            lab_id=lab.lab_id,
        ))
    await db.commit()

    lab_qs = (await db.execute(
        select(EvaluationQuestion)
        .where(EvaluationQuestion.lab_id == lab.lab_id)
        .order_by(EvaluationQuestion.display_order)
    )).scalars().all()
    return lab_qs


@router.post("/labs/evaluation-questions", response_model=QuestionOut, status_code=201)
async def add_lab_evaluation_question(
    payload: QuestionCreate,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Add a new question to this lab's custom evaluation question set.

    If the lab does not yet have any custom questions, the global defaults are
    first copied into the lab's question bank before appending the new entry.
    The new question is assigned the next available ``display_order`` value.

    Args:
        payload: The request body containing the ``question_text`` and an
            optional ``max_score`` (defaults to 5).
        lab: The lab to add the question to, resolved by
            :func:`~app.api.v1.labs.dependencies.get_current_director_lab`.
        db: An async SQLAlchemy session, injected by
            :func:`~app.core.db.get_db_session`.

    Returns:
        The newly created :class:`QuestionOut` object with HTTP 201.

    Raises:
        HTTPException: 403 if the caller is not a director of the active lab.
    """
    existing = (await db.execute(
        select(EvaluationQuestion)
        .where(EvaluationQuestion.lab_id == lab.lab_id)
        .order_by(EvaluationQuestion.display_order)
    )).scalars().all()

    if not existing:
        # Bootstrap: copy global defaults into lab-specific set
        globals_ = (await db.execute(
            select(EvaluationQuestion).where(EvaluationQuestion.lab_id.is_(None))
            .order_by(EvaluationQuestion.display_order)
        )).scalars().all()
        for g in globals_:
            db.add(EvaluationQuestion(
                question_text=g.question_text,
                max_score=g.max_score,
                display_order=g.display_order,
                lab_id=lab.lab_id,
            ))
        await db.flush()
        existing = (await db.execute(
            select(EvaluationQuestion)
            .where(EvaluationQuestion.lab_id == lab.lab_id)
            .order_by(EvaluationQuestion.display_order)
        )).scalars().all()

    next_order = (max(q.display_order for q in existing) + 1) if existing else 1
    q = EvaluationQuestion(
        question_text=payload.question_text,
        max_score=payload.max_score,
        display_order=next_order,
        lab_id=lab.lab_id,
    )
    db.add(q)
    await db.commit()
    await db.refresh(q)
    return q


@router.delete("/labs/evaluation-questions/{question_id}", status_code=204)
async def delete_lab_evaluation_question(
    question_id: UUID,
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Remove a question from this lab's custom set."""
    q = (await db.execute(
        select(EvaluationQuestion).where(
            EvaluationQuestion.question_id == question_id,
            EvaluationQuestion.lab_id == lab.lab_id,
        )
    )).scalar_one_or_none()
    if not q:
        raise HTTPException(404, "Question not found in this lab's question set")
    await db.delete(q)
    await db.commit()


@router.post("/labs/evaluation-questions/reset", status_code=204)
async def reset_lab_evaluation_questions(
    lab: Lab = Depends(get_current_director_lab),
    db: AsyncSession = Depends(get_db_session),
):
    """Delete all lab-specific questions, reverting to global defaults."""
    qs = (await db.execute(
        select(EvaluationQuestion).where(EvaluationQuestion.lab_id == lab.lab_id)
    )).scalars().all()
    for q in qs:
        await db.delete(q)
    await db.commit()


@router.get("/papers/{paper_id}/reviewers-to-evaluate", response_model=list[ReviewerToEvaluate])
async def get_reviewers_to_evaluate(
    paper_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """List reviewers the author can evaluate for a paper.

    Only reviewers who have submitted a completed review are included.
    Reviewer identities are masked (blind review).
    """
    paper = await _require_paper_author(paper_id, current_user.user_id, db)

    # Restrict to assignments from the current submission round (after a
    # resubmit, paper.submitted_at is bumped — older rounds are independent).
    asgn_filters = [Assignment.paper_id == paper_id]
    if paper.submitted_at is not None:
        asgn_filters.append(Assignment.created_at >= paper.submitted_at)

    stmt = (
        select(Assignment.assignment_id, Assignment.reviewer_id, User.full_name, User.email)
        .join(Review, Review.assignment_id == Assignment.assignment_id)
        .outerjoin(User, User.user_id == Assignment.reviewer_id)
        .where(*asgn_filters)
        .order_by(Assignment.created_at)
    )
    rows = (await db.execute(stmt)).all()

    if not rows:
        return []

    # Which reviewer_ids has this author already evaluated *in the current
    # round*? Evaluations from previous rounds don't count.
    eval_filters = [
        ReviewerEvaluation.paper_id == paper_id,
        ReviewerEvaluation.author_id == current_user.user_id,
    ]
    if paper.submitted_at is not None:
        eval_filters.append(ReviewerEvaluation.submitted_at >= paper.submitted_at)
    evaluated_result = await db.execute(
        select(ReviewerEvaluation.reviewer_id).where(*eval_filters)
    )
    already_evaluated = {r[0] for r in evaluated_result.all()}

    return [
        ReviewerToEvaluate(
            reviewer_id=reviewer_id,
            reviewer_name=full_name or email or f"Reviewer {idx + 1}",
            masked_name=f"Reviewer {idx + 1}",
            already_evaluated=reviewer_id in already_evaluated,
        )
        for idx, (_, reviewer_id, full_name, email) in enumerate(rows)
    ]


@router.post("/papers/{paper_id}/evaluations", response_model=EvaluationOut, status_code=201)
async def submit_evaluation(
    paper_id: UUID,
    payload: EvaluationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Submit an evaluation for a reviewer on a paper.

    Rules:
    - Caller must be an author of the paper.
    - The reviewer must have submitted a completed review for this paper.
    - An author can only evaluate each reviewer once per paper.
    - `scores` must have exactly as many entries as there are evaluation questions.
    - Each score must be between 1 and the question's max_score (default 5).
    """
    paper = await _require_paper_author(paper_id, current_user.user_id, db)

    # Verify the reviewer has a completed review *in the current round* for
    # this paper. After a resubmit, only assignments created at/after the new
    # submitted_at count.
    review_filters = [
        Assignment.paper_id == paper_id,
        Assignment.reviewer_id == payload.reviewer_id,
    ]
    if paper.submitted_at is not None:
        review_filters.append(Assignment.created_at >= paper.submitted_at)
    review_check = await db.execute(
        select(Assignment.assignment_id)
        .join(Review, Review.assignment_id == Assignment.assignment_id)
        .where(*review_filters)
    )
    if review_check.first() is None:
        raise HTTPException(
            status_code=400,
            detail="This reviewer has not submitted a review for the paper yet",
        )

    # Prevent duplicate evaluation in the current round only — the same
    # reviewer can be evaluated again if they review a later resubmit.
    dup_filters = [
        ReviewerEvaluation.paper_id == paper_id,
        ReviewerEvaluation.reviewer_id == payload.reviewer_id,
        ReviewerEvaluation.author_id == current_user.user_id,
    ]
    if paper.submitted_at is not None:
        dup_filters.append(ReviewerEvaluation.submitted_at >= paper.submitted_at)
    dup = await db.execute(select(ReviewerEvaluation).where(*dup_filters))
    if dup.first() is not None:
        raise HTTPException(
            status_code=409,
            detail="You have already evaluated this reviewer for this paper",
        )

    # Resolve the questions for this paper's lab (lab-specific if customized, else globals)
    lab_qs = (await db.execute(
        select(EvaluationQuestion)
        .where(EvaluationQuestion.lab_id == paper.lab_id)
        .order_by(EvaluationQuestion.display_order)
    )).scalars().all()
    questions = lab_qs if lab_qs else (await db.execute(
        select(EvaluationQuestion)
        .where(EvaluationQuestion.lab_id.is_(None))
        .order_by(EvaluationQuestion.display_order)
    )).scalars().all()

    question_count = len(questions)
    if len(payload.scores) != question_count:
        raise HTTPException(
            status_code=400,
            detail=f"Expected {question_count} scores, got {len(payload.scores)}",
        )
    for i, (score, q) in enumerate(zip(payload.scores, questions)):
        if score < 1 or score > q.max_score:
            raise HTTPException(
                status_code=400,
                detail=f"Score for question {i + 1} must be between 1 and {q.max_score}",
            )

    average = round(sum(payload.scores) / len(payload.scores), 2)

    evaluation = ReviewerEvaluation(
        paper_id=paper_id,
        author_id=current_user.user_id,
        reviewer_id=payload.reviewer_id,
        scores=payload.scores,
        average_score=average,
        comments=payload.comments,
        request_new_reviewer=payload.do_not_work_again,
        submitted_at=datetime.now(timezone.utc),
    )
    db.add(evaluation)

    # Update the reviewer's running average point on their LabMember record
    await db.flush()
    avg_result = await db.execute(
        select(func.avg(ReviewerEvaluation.average_score)).where(
            ReviewerEvaluation.reviewer_id == payload.reviewer_id
        )
    )
    new_point = float(avg_result.scalar_one() or average)

    member_result = await db.execute(
        select(LabMember).where(
            LabMember.user_id == payload.reviewer_id,
            LabMember.lab_id == paper.lab_id,
        )
    )
    member = member_result.scalar_one_or_none()
    if member:
        member.reviewer_point = round(new_point, 2)

    await db.commit()
    await db.refresh(evaluation)
    return EvaluationOut(
        evaluation_id=evaluation.evaluation_id,
        paper_id=evaluation.paper_id,
        author_id=evaluation.author_id,
        reviewer_id=evaluation.reviewer_id,
        scores=evaluation.scores,
        average_score=evaluation.average_score,
        comments=evaluation.comments,
        do_not_work_again=evaluation.request_new_reviewer,
        submitted_at=evaluation.submitted_at,
    )


@router.get("/papers/{paper_id}/evaluations", response_model=list[EvaluationOut])
async def get_paper_evaluations(
    paper_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Get evaluations for a paper.

    Authors see only their own evaluations (reviewer still masked at the frontend).
    Lab coordinators see all evaluations for papers in their lab.
    """
    paper_result = await db.execute(select(Paper).where(Paper.paper_id == paper_id))
    paper = paper_result.scalar_one_or_none()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    is_author = current_user.user_id in (paper.author_ids or [])

    # Check if caller is a coordinator for this paper's lab
    dir_result = await db.execute(
        select(LabDirector).where(
            LabDirector.user_id == current_user.user_id,
            LabDirector.lab_id == paper.lab_id,
        )
    )
    is_coordinator = dir_result.scalar_one_or_none() is not None

    if not is_author and not is_coordinator:
        raise HTTPException(status_code=403, detail="Access denied")

    stmt = select(ReviewerEvaluation).where(ReviewerEvaluation.paper_id == paper_id)
    if is_author and not is_coordinator:
        stmt = stmt.where(ReviewerEvaluation.author_id == current_user.user_id)

    rows = (await db.execute(stmt)).scalars().all()
    return [
        EvaluationOut(
            evaluation_id=e.evaluation_id,
            paper_id=e.paper_id,
            author_id=e.author_id,
            reviewer_id=e.reviewer_id,
            scores=e.scores,
            average_score=e.average_score,
            comments=e.comments,
            do_not_work_again=e.request_new_reviewer,
            submitted_at=e.submitted_at,
        )
        for e in rows
    ]


@router.get("/reviewers/{reviewer_id}/evaluation-summary", response_model=ReviewerEvaluationSummary)
async def get_reviewer_evaluation_summary(
    reviewer_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Aggregate evaluation stats for a reviewer — lab coordinator only.

    Returns: total evaluations received, overall average score, and how many
    authors have flagged them with 'do not work again'.
    """
    await _require_lab_director(current_user.user_id, db)

    result = await db.execute(
        select(
            func.count(ReviewerEvaluation.evaluation_id),
            func.avg(ReviewerEvaluation.average_score),
            func.sum(cast(ReviewerEvaluation.request_new_reviewer, Integer)),
        ).where(ReviewerEvaluation.reviewer_id == reviewer_id)
    )
    row = result.one()
    count, avg, dnwa_sum = row

    if not count:
        raise HTTPException(status_code=404, detail="No evaluations found for this reviewer")

    user_result = await db.execute(select(User).where(User.user_id == reviewer_id))
    reviewer = user_result.scalar_one_or_none()

    return ReviewerEvaluationSummary(
        reviewer_id=reviewer_id,
        reviewer_name=reviewer.full_name if reviewer else None,
        reviewer_email=reviewer.email if reviewer else None,
        evaluation_count=count,
        overall_average=round(float(avg or 0), 2),
        do_not_work_again_count=int(dnwa_sum or 0),
    )
