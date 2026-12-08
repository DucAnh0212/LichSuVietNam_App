import logging
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from auth_utils import (
    get_optional_current_user,
    resolve_actor_user_id,
    resolve_optional_user_id,
)
from database_config import (
    BinhLuan,
    CauHoiOnTap,
    CauHoiQuiz,
    GiaiDoanLichSu,
    KetQuaQuiz,
    SuKien,
    User,
)
from deps import (
    PG_INT_MAX,
    PG_INT_MIN,
    check_rate_limit,
    get_db,
    get_quiz_db,
    get_thumbnail_subquery,
    serialize_question,
)

logger = logging.getLogger(__name__)

router = APIRouter()


class QuizResultCreateRequest(BaseModel):
    id_user: Optional[uuid.UUID] = None
    id_sukien: Optional[int] = Field(None, ge=PG_INT_MIN, le=PG_INT_MAX)
    loai_quiz: str = Field("EVENT_QUIZ", max_length=30)
    diem_so: int = Field(..., ge=0, le=PG_INT_MAX)
    tong_so_cau: int = Field(..., ge=1, le=PG_INT_MAX)
    danh_gia: Optional[str] = Field(None, max_length=500)


class CommentCreateRequest(BaseModel):
    id_sukien: int = Field(..., ge=PG_INT_MIN, le=PG_INT_MAX)
    id_user: Optional[uuid.UUID] = None
    noi_dung: str = Field(..., min_length=1, max_length=2000)
    ten_hien_thi: Optional[str] = Field(None, max_length=100)


class CommentUpdateRequest(BaseModel):
    id_user: Optional[uuid.UUID] = None
    noi_dung: str = Field(..., min_length=1, max_length=2000)


def serialize_quiz_result(r: KetQuaQuiz) -> dict:
    """Chuẩn hóa dữ liệu kết quả làm bài Quiz."""
    return {
        "id": r.id,
        "id_user": str(r.id_user),
        "id_sukien": r.id_sukien,
        "loai_quiz": r.loai_quiz,
        "diem_so": r.diem_so,
        "tong_so_cau": r.tong_so_cau,
        "phan_tram_dung": r.phan_tram_dung,
        "danh_gia": r.danh_gia,
        "completed_at": r.completed_at,
    }


def serialize_comment(c: BinhLuan, viewer_user_id: Optional[uuid.UUID] = None) -> dict:
    """Chuẩn hóa dữ liệu bình luận cho màn hình diễn đàn."""
    return {
        "id": c.id,
        "id_sukien": c.id_sukien,
        "id_user": str(c.id_user),
        "ten_hien_thi": c.ten_hien_thi,
        "noi_dung": c.noi_dung,
        "is_owner": bool(viewer_user_id is not None and c.id_user == viewer_user_id),
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }


def _parse_exclude_ids(exclude_ids: Optional[str]) -> List[int]:
    """Chuyển chuỗi '1,2,3' thành danh sách ID INT4 hợp lệ để lọc không lặp câu hỏi."""
    if not exclude_ids or not exclude_ids.strip():
        return []
    parsed: List[int] = []
    for raw in exclude_ids.split(","):
        token = raw.strip()
        if not token:
            continue
        try:
            val = int(token)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"exclude_ids chứa giá trị không hợp lệ: '{token}'",
            )
        if not (PG_INT_MIN <= val <= PG_INT_MAX):
            raise HTTPException(
                status_code=400,
                detail=f"exclude_ids vượt giới hạn số nguyên 32-bit: {val}",
            )
        parsed.append(val)
        if len(parsed) >= 500:
            break
    return parsed


def _build_review_question_base_query(
    quiz_db: Session,
    main_db: Session,
    era_id: Optional[int] = None,
    event_id: Optional[int] = None,
):
    """Dựng query lọc câu hỏi ôn tập theo thời kỳ / sự kiện (cô lập lỗi DB 1 và kiểm tra era_id tồn tại)."""
    query = quiz_db.query(CauHoiOnTap)
    if era_id is not None:
        try:
            era_exists = main_db.query(GiaiDoanLichSu.id).filter(GiaiDoanLichSu.id == era_id).first()
            if not era_exists:
                raise HTTPException(status_code=404, detail="Không tìm thấy giai đoạn lịch sử")
            era_event_ids = [
                row[0]
                for row in main_db.query(SuKien.id).filter(SuKien.id_giai_doan == era_id).all()
            ]
        except HTTPException:
            raise
        except SQLAlchemyError:
            logger.exception("Lỗi tra cứu sự kiện theo era_id=%s trên DB 1", era_id)
            main_db.rollback()
            raise HTTPException(
                status_code=503,
                detail="Không thể lọc câu hỏi theo thời kỳ do cơ sở dữ liệu sự kiện tạm thời không khả dụng",
            )
        if not era_event_ids:
            return None
        query = query.filter(CauHoiOnTap.id_sukien.in_(era_event_ids))

    if event_id is not None:
        query = query.filter(CauHoiOnTap.id_sukien == event_id)

    return query


# 6. API QUIZ LUYỆN TẬP SỰ KIỆN & CÂU HỎI ÔN TẬP TỔNG HỢP (ĐỌC TỪ DB TÙNG)

@router.get("/api/v1/quiz/event/{event_id}", tags=["Quiz (Luyện tập Sự kiện)"])
def get_event_quiz(
    event_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: ID người dùng để trả kèm trạng thái đã làm Quiz"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_quiz_db),
):
    """Lấy câu hỏi Quiz dành riêng cho 1 sự kiện từ bảng cau_hoi_quiz (kèm user_status nếu có)."""
    effective_user_id = resolve_optional_user_id(current_user, user_id)

    try:
        questions = (
            db.query(CauHoiQuiz)
            .filter(CauHoiQuiz.id_sukien == event_id)
            .order_by(CauHoiQuiz.id.asc())
            .all()
        )

        user_status = None
        if effective_user_id is not None:
            agg = (
                db.query(
                    func.count(KetQuaQuiz.id),
                    func.max(KetQuaQuiz.phan_tram_dung),
                    func.max(KetQuaQuiz.completed_at),
                )
                .filter(
                    KetQuaQuiz.id_user == effective_user_id,
                    KetQuaQuiz.id_sukien == event_id,
                )
                .first()
            )
            attempts_count = int(agg[0] or 0) if agg else 0
            best_pct = float(agg[1]) if (agg and agg[1] is not None) else 0.0
            last_completed_at = agg[2] if (agg and attempts_count > 0) else None
            user_status = {
                "user_id": str(effective_user_id),
                "attempts_count": attempts_count,
                "best_percentage": best_pct,
                "is_passed": best_pct >= 50.0,
                "last_completed_at": last_completed_at,
            }
    except SQLAlchemyError:
        logger.exception("Lỗi đọc cau_hoi_quiz cho event %s", event_id)
        db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Quiz tạm thời không khả dụng")

    return {
        "event_id": event_id,
        "total_questions": len(questions),
        "user_status": user_status,
        "questions": [serialize_question(q) for q in questions],
    }


@router.get("/api/v1/cau-hoi-on-tap/all", tags=["Câu Hỏi Ôn Tập (Tổng hợp)"])
def get_all_questions(
    era_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Lọc câu hỏi theo ID giai đoạn lịch sử"),
    event_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Lọc câu hỏi theo ID sự kiện"),
    quiz_db: Session = Depends(get_quiz_db),
    main_db: Session = Depends(get_db),
):
    """Lấy toàn bộ danh sách câu hỏi ôn tập từ bảng cau_hoi_on_tap (hỗ trợ lọc theo giai đoạn hoặc sự kiện)."""
    base_q = _build_review_question_base_query(quiz_db, main_db, era_id=era_id, event_id=event_id)
    try:
        questions = base_q.order_by(CauHoiOnTap.id.asc()).all() if base_q is not None else []
    except SQLAlchemyError:
        logger.exception("Lỗi đọc toàn bộ cau_hoi_on_tap")
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Quiz tạm thời không khả dụng")
    return {
        "era_id": era_id,
        "event_id": event_id,
        "total_questions": len(questions),
        "questions": [serialize_question(q) for q in questions],
    }


@router.get("/api/v1/cau-hoi-on-tap/random", tags=["Câu Hỏi Ôn Tập (Tổng hợp)"])
def get_random_questions(
    limit: int = Query(10, ge=1, le=100, description="Số lượng câu hỏi ngẫu nhiên cần lấy"),
    era_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Lọc câu hỏi theo ID giai đoạn lịch sử"),
    event_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Lọc câu hỏi theo ID sự kiện"),
    exclude_ids: Optional[str] = Query(
        None,
        max_length=2000,
        description="Các ID câu hỏi đã làm cách nhau bởi dấu phẩy (VD: 1,2,3) để tránh lặp",
    ),
    quiz_db: Session = Depends(get_quiz_db),
    main_db: Session = Depends(get_db),
):
    """Lấy ngẫu nhiên N câu hỏi ôn tập từ bảng cau_hoi_on_tap (hỗ trợ lọc thời kỳ/sự kiện & chống lặp)."""
    excluded = _parse_exclude_ids(exclude_ids)
    base_q = _build_review_question_base_query(quiz_db, main_db, era_id=era_id, event_id=event_id)
    if base_q is None:
        return {
            "era_id": era_id,
            "event_id": event_id,
            "excluded_count": len(excluded),
            "total_questions": 0,
            "questions": [],
        }

    try:
        query = base_q.filter(~CauHoiOnTap.id.in_(excluded)) if excluded else base_q
        questions = query.order_by(func.random()).limit(limit).all()

        # Nếu đã loại trừ hết ngân hàng trong phạm vi chọn, quay vòng lấy lại trong đúng phạm vi đó
        if not questions and excluded:
            questions = base_q.order_by(func.random()).limit(limit).all()
    except SQLAlchemyError:
        logger.exception("Lỗi lấy câu hỏi ngẫu nhiên từ DB 2")
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Quiz tạm thời không khả dụng")

    return {
        "era_id": era_id,
        "event_id": event_id,
        "excluded_count": len(excluded),
        "total_questions": len(questions),
        "questions": [serialize_question(q) for q in questions],
    }


# 7. API KẾT QUẢ QUIZ & THEO DÕI TIẾN ĐỘ LÀM BÀI

@router.post("/api/v1/quiz/results", status_code=status.HTTP_201_CREATED, tags=["Quiz Results (Tiến độ Quiz)"])
def save_quiz_result(
    req: QuizResultCreateRequest,
    request: Request,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Lưu kết quả làm bài Quiz/Ôn tập cho người dùng."""
    check_rate_limit(request, "quiz_results_create", max_calls=30, window_sec=60)
    user_id = resolve_actor_user_id(current_user, req.id_user)

    if req.tong_so_cau <= 0:
        raise HTTPException(status_code=400, detail="Tổng số câu phải lớn hơn 0")
    if req.diem_so < 0 or req.diem_so > req.tong_so_cau:
        raise HTTPException(status_code=400, detail="Điểm số không hợp lệ (phải nằm trong khoảng 0..tong_so_cau)")

    loai_quiz = req.loai_quiz.strip().upper()
    if loai_quiz not in ("EVENT_QUIZ", "ON_TAP"):
        raise HTTPException(status_code=400, detail="loai_quiz chỉ hỗ trợ 'EVENT_QUIZ' hoặc 'ON_TAP'")
    if loai_quiz == "EVENT_QUIZ" and req.id_sukien is None:
        raise HTTPException(status_code=400, detail="id_sukien là bắt buộc khi loai_quiz là 'EVENT_QUIZ'")

    if req.id_sukien is not None:
        try:
            if not db.query(SuKien.id).filter(SuKien.id == req.id_sukien).first():
                raise HTTPException(status_code=404, detail="Không tìm thấy sự kiện lịch sử tương ứng")
        except HTTPException:
            raise
        except SQLAlchemyError:
            logger.exception("Lỗi xác minh sự kiện %s khi lưu kết quả quiz", req.id_sukien)
            db.rollback()
            raise HTTPException(status_code=503, detail="Cơ sở dữ liệu sự kiện tạm thời không khả dụng")

    phan_tram = round((req.diem_so / req.tong_so_cau) * 100, 2)
    danh_gia = req.danh_gia.strip() if req.danh_gia else None
    if not danh_gia:
        if phan_tram >= 80:
            danh_gia = "Xuất sắc! Bạn đã nắm vững kiến thức lịch sử."
        elif phan_tram >= 50:
            danh_gia = "Khá tốt! Hãy ôn tập thêm để đạt điểm tối đa."
        else:
            danh_gia = "Cần ôn tập lại nội dung sự kiện này."

    new_result = KetQuaQuiz(
        id_user=user_id,
        id_sukien=req.id_sukien,
        loai_quiz=loai_quiz,
        diem_so=req.diem_so,
        tong_so_cau=req.tong_so_cau,
        phan_tram_dung=phan_tram,
        danh_gia=danh_gia,
    )
    quiz_db.add(new_result)
    try:
        quiz_db.commit()
    except IntegrityError:
        quiz_db.rollback()
        raise HTTPException(status_code=400, detail="Không thể lưu kết quả Quiz do lỗi ràng buộc dữ liệu")
    except SQLAlchemyError:
        logger.exception("Lỗi lưu ket_qua_quiz cho user %s", user_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Quiz tạm thời không khả dụng")
    quiz_db.refresh(new_result)

    return {
        "message": "Lưu kết quả Quiz thành công",
        "result": serialize_quiz_result(new_result),
    }


@router.get("/api/v1/quiz/results/{user_id}", tags=["Quiz Results (Tiến độ Quiz)"])
def get_user_quiz_results(
    user_id: uuid.UUID,
    event_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX, description="Lọc lịch sử theo 1 sự kiện cụ thể"),
    loai_quiz: Optional[str] = Query(None, max_length=30, description="Lọc theo loại bài: EVENT_QUIZ hoặc ON_TAP"),
    page: int = Query(1, ge=1, le=10000, description="Trang hiện tại (bắt đầu từ 1)"),
    limit: int = Query(20, ge=1, le=100, description="Số lần làm bài mỗi trang"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Lấy thống kê tiến độ làm Quiz và lịch sử phân trang bằng truy vấn tổng hợp SQL."""
    actor_id = resolve_actor_user_id(current_user, user_id)

    normalized_type = None
    if loai_quiz is not None and loai_quiz.strip():
        normalized_type = loai_quiz.strip().upper()
        if normalized_type not in ("EVENT_QUIZ", "ON_TAP"):
            raise HTTPException(status_code=400, detail="loai_quiz chỉ hỗ trợ 'EVENT_QUIZ' hoặc 'ON_TAP'")

    try:
        filters = [KetQuaQuiz.id_user == actor_id]
        if event_id is not None:
            filters.append(KetQuaQuiz.id_sukien == event_id)
        if normalized_type is not None:
            filters.append(KetQuaQuiz.loai_quiz == normalized_type)

        agg_row = (
            quiz_db.query(
                func.count(KetQuaQuiz.id),
                func.coalesce(func.sum(case((KetQuaQuiz.phan_tram_dung >= 50.0, 1), else_=0)), 0),
                func.avg(KetQuaQuiz.phan_tram_dung),
                func.max(KetQuaQuiz.phan_tram_dung),
            )
            .filter(*filters)
            .first()
        )
        completed_rows = (
            quiz_db.query(KetQuaQuiz.id_sukien)
            .filter(*filters, KetQuaQuiz.id_sukien.isnot(None), KetQuaQuiz.phan_tram_dung >= 50.0)
            .distinct()
            .order_by(KetQuaQuiz.id_sukien.asc())
            .all()
        )
        offset = (page - 1) * limit
        paged_attempts = (
            quiz_db.query(KetQuaQuiz)
            .filter(*filters)
            .order_by(KetQuaQuiz.completed_at.desc(), KetQuaQuiz.id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
    except SQLAlchemyError:
        logger.exception("Lỗi đọc kết quả quiz cho user %s", actor_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Quiz tạm thời không khả dụng")

    total_attempts = int(agg_row[0] or 0) if agg_row else 0
    passed_attempts = int(agg_row[1] or 0) if agg_row else 0
    avg_percentage = round(float(agg_row[2]), 2) if (agg_row and agg_row[2] is not None) else 0.0
    best_percentage = float(agg_row[3]) if (agg_row and agg_row[3] is not None) else 0.0
    completed_event_ids = [r[0] for r in completed_rows]

    return {
        "user_id": str(actor_id),
        "loai_quiz": normalized_type,
        "page": page,
        "limit": limit,
        "has_more": (offset + len(paged_attempts)) < total_attempts,
        "total_attempts": total_attempts,
        "passed_attempts": passed_attempts,
        "average_percentage": avg_percentage,
        "best_percentage": best_percentage,
        "completed_event_ids": completed_event_ids,
        "history": [serialize_quiz_result(a) for a in paged_attempts],
    }


# 8. API DIỄN ĐÀN BÌNH LUẬN THEO SỰ KIỆN & DIỄN ĐÀN TỔNG HỢP

@router.get("/api/v1/comments/forum", tags=["Comments (Diễn đàn Bình luận)"])
def get_forum_overview(
    page: int = Query(1, ge=1, le=10000, description="Trang bình luận mới nhất (bắt đầu từ 1)"),
    limit: int = Query(20, ge=1, le=100, description="Số bình luận mỗi trang"),
    hot_limit: int = Query(5, ge=1, le=20, description="Số sự kiện sôi nổi nhất"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Tổng hợp cho tab Diễn đàn: các sự kiện đang thảo luận sôi nổi nhất và luồng bình luận mới nhất kèm tên sự kiện."""
    viewer_id = current_user.id if current_user is not None else None
    try:
        total_comments = quiz_db.query(func.count(BinhLuan.id)).scalar() or 0
        offset = (page - 1) * limit
        recent_rows = (
            quiz_db.query(BinhLuan)
            .order_by(BinhLuan.created_at.desc(), BinhLuan.id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
        hot_rows = (
            quiz_db.query(
                BinhLuan.id_sukien,
                func.count(BinhLuan.id).label("comment_count"),
                func.max(BinhLuan.created_at).label("last_comment_at"),
            )
            .group_by(BinhLuan.id_sukien)
            .order_by(func.count(BinhLuan.id).desc(), func.max(BinhLuan.created_at).desc())
            .limit(hot_limit)
            .all()
        )
    except SQLAlchemyError:
        logger.exception("Lỗi đọc diễn đàn bình luận từ DB 2")
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Diễn đàn tạm thời không khả dụng")

    # Ghép metadata sự kiện từ DB 1 trong 1 truy vấn batch duy nhất (cô lập lỗi DB 1)
    needed_event_ids = sorted(
        {c.id_sukien for c in recent_rows} | {h.id_sukien for h in hot_rows}
    )
    event_meta = {}
    if needed_event_ids:
        try:
            thumb_sub = get_thumbnail_subquery(db)
            ev_rows = (
                db.query(
                    SuKien.id,
                    SuKien.ten_sukien,
                    SuKien.nam_dien_ra,
                    thumb_sub.c.thumbnail_url,
                )
                .outerjoin(thumb_sub, thumb_sub.c.id_sukien == SuKien.id)
                .filter(SuKien.id.in_(needed_event_ids))
                .all()
            )
            event_meta = {
                r.id: {
                    "ten_sukien": r.ten_sukien,
                    "nam_dien_ra": r.nam_dien_ra,
                    "thumbnail_url": r.thumbnail_url,
                }
                for r in ev_rows
            }
        except SQLAlchemyError:
            logger.warning("Không thể ghép metadata sự kiện cho diễn đàn từ DB 1", exc_info=True)
            db.rollback()

    hot_events = [
        {
            "id_sukien": h.id_sukien,
            "ten_sukien": event_meta.get(h.id_sukien, {}).get("ten_sukien"),
            "nam_dien_ra": event_meta.get(h.id_sukien, {}).get("nam_dien_ra"),
            "thumbnail_url": event_meta.get(h.id_sukien, {}).get("thumbnail_url"),
            "comment_count": h.comment_count,
            "last_comment_at": h.last_comment_at,
        }
        for h in hot_rows
    ]

    recent_comments = []
    for c in recent_rows:
        item = serialize_comment(c, viewer_user_id=viewer_id)
        meta = event_meta.get(c.id_sukien, {})
        item["ten_sukien"] = meta.get("ten_sukien")
        item["nam_dien_ra"] = meta.get("nam_dien_ra")
        item["thumbnail_url"] = meta.get("thumbnail_url")
        recent_comments.append(item)

    return {
        "page": page,
        "limit": limit,
        "total_comments": total_comments,
        "has_more": (offset + len(recent_rows)) < total_comments,
        "hot_events": hot_events,
        "comments": recent_comments,
    }


@router.get("/api/v1/comments/event/{event_id}", tags=["Comments (Diễn đàn Bình luận)"])
def get_event_comments(
    event_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    page: int = Query(1, ge=1, le=10000, description="Trang hiện tại (bắt đầu từ 1)"),
    limit: int = Query(20, ge=1, le=100, description="Số bình luận mỗi trang"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Lấy danh sách bình luận theo sự kiện có phân trang."""
    viewer_id = current_user.id if current_user is not None else None
    try:
        base_query = quiz_db.query(BinhLuan).filter(BinhLuan.id_sukien == event_id)
        total_comments = base_query.count()
        offset = (page - 1) * limit
        rows = (
            base_query.order_by(BinhLuan.created_at.desc(), BinhLuan.id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )
    except SQLAlchemyError:
        logger.exception("Lỗi đọc bình luận sự kiện %s", event_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Diễn đàn tạm thời không khả dụng")
    return {
        "event_id": event_id,
        "page": page,
        "limit": limit,
        "total_comments": total_comments,
        "has_more": (offset + len(rows)) < total_comments,
        "comments": [serialize_comment(c, viewer_user_id=viewer_id) for c in rows],
    }


@router.post("/api/v1/comments", status_code=status.HTTP_201_CREATED, tags=["Comments (Diễn đàn Bình luận)"])
def create_comment(
    req: CommentCreateRequest,
    request: Request,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Đăng bình luận mới cho một sự kiện lịch sử."""
    check_rate_limit(request, "comments_create", max_calls=20, window_sec=60)
    user_id = resolve_actor_user_id(current_user, req.id_user, require_db_user=db)

    clean_content = req.noi_dung.strip()
    if not clean_content:
        raise HTTPException(status_code=400, detail="Nội dung bình luận không được để trống")

    try:
        if not db.query(SuKien.id).filter(SuKien.id == req.id_sukien).first():
            raise HTTPException(status_code=404, detail="Không tìm thấy sự kiện lịch sử để bình luận")
        author = current_user or db.query(User).filter(User.id == user_id).first()
    except HTTPException:
        raise
    except SQLAlchemyError:
        logger.exception("Lỗi kiểm tra sự kiện %s trước khi tạo bình luận", req.id_sukien)
        db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu sự kiện tạm thời không khả dụng")

    fallback_name = (author.ho_ten or author.username) if author else "Người dùng"
    display_name = (req.ten_hien_thi.strip() if req.ten_hien_thi else None) or fallback_name
    display_name = display_name[:100]

    comment = BinhLuan(
        id_sukien=req.id_sukien,
        id_user=user_id,
        ten_hien_thi=display_name,
        noi_dung=clean_content,
    )
    quiz_db.add(comment)
    try:
        quiz_db.commit()
    except IntegrityError:
        quiz_db.rollback()
        raise HTTPException(status_code=400, detail="Không thể đăng bình luận do lỗi ràng buộc dữ liệu")
    except SQLAlchemyError:
        logger.exception("Lỗi lưu bình luận cho user %s", user_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Diễn đàn tạm thời không khả dụng")
    quiz_db.refresh(comment)

    return {
        "message": "Đăng bình luận thành công",
        "comment": serialize_comment(comment, viewer_user_id=user_id),
    }


@router.put("/api/v1/comments/{comment_id}", tags=["Comments (Diễn đàn Bình luận)"])
def update_comment(
    req: CommentUpdateRequest,
    request: Request,
    comment_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Chỉnh sửa nội dung bình luận của chính người dùng."""
    check_rate_limit(request, "comments_update", max_calls=20, window_sec=60)
    user_id = resolve_actor_user_id(current_user, req.id_user)

    clean_content = req.noi_dung.strip()
    if not clean_content:
        raise HTTPException(status_code=400, detail="Nội dung bình luận không được để trống")

    try:
        comment = quiz_db.query(BinhLuan).filter(BinhLuan.id == comment_id).first()
    except SQLAlchemyError:
        logger.exception("Lỗi đọc bình luận %s để cập nhật", comment_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Diễn đàn tạm thời không khả dụng")

    if not comment:
        raise HTTPException(status_code=404, detail="Không tìm thấy bình luận")
    if comment.id_user != user_id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền chỉnh sửa bình luận này")

    comment.noi_dung = clean_content
    try:
        quiz_db.commit()
        quiz_db.refresh(comment)
    except SQLAlchemyError:
        logger.exception("Lỗi cập nhật bình luận %s", comment_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Diễn đàn tạm thời không khả dụng")

    return {
        "message": "Cập nhật bình luận thành công",
        "comment": serialize_comment(comment, viewer_user_id=user_id),
    }


@router.delete("/api/v1/comments/{comment_id}", tags=["Comments (Diễn đàn Bình luận)"])
def delete_comment(
    request: Request,
    comment_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: phải khớp chủ tài khoản từ Bearer token"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Xóa bình luận của chính người dùng (hoặc quản trị viên)."""
    check_rate_limit(request, "comments_delete", max_calls=20, window_sec=60)
    actor_id = resolve_actor_user_id(current_user, user_id)
    is_admin = bool(current_user is not None and (current_user.role or "").upper() == "ADMIN")

    try:
        comment = quiz_db.query(BinhLuan).filter(BinhLuan.id == comment_id).first()
        if not comment:
            raise HTTPException(status_code=404, detail="Không tìm thấy bình luận")
        if comment.id_user != actor_id and not is_admin:
            raise HTTPException(status_code=403, detail="Bạn không có quyền xóa bình luận này")

        quiz_db.delete(comment)
        quiz_db.commit()
    except HTTPException:
        raise
    except SQLAlchemyError:
        logger.exception("Lỗi xóa bình luận %s", comment_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Diễn đàn tạm thời không khả dụng")
    return {"message": "Đã xóa bình luận thành công", "deleted_id": comment_id}
