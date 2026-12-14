import json
import logging
import uuid
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_
from sqlalchemy.dialects.postgresql import insert as pg_insert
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
    ThongBao,
    TienTrinhQuiz,
    User,
)
from deps import (
    PG_BIGINT_MAX,
    PG_INT_MAX,
    PG_INT_MIN,
    check_rate_limit,
    format_relative_time_vi,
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
    era_id: Optional[int] = Field(None, ge=PG_INT_MIN, le=PG_INT_MAX)
    scope_key: Optional[str] = Field(None, max_length=100)
    loai_quiz: str = Field("EVENT_QUIZ", max_length=30)
    diem_so: int = Field(..., ge=0, le=PG_INT_MAX)
    tong_so_cau: int = Field(..., ge=1, le=PG_INT_MAX)
    danh_gia: Optional[str] = Field(None, max_length=500)


class QuizProgressUpsertRequest(BaseModel):
    id_user: Optional[uuid.UUID] = None
    loai_quiz: str = Field("EVENT_QUIZ", max_length=30)
    id_sukien: Optional[int] = Field(None, ge=PG_INT_MIN, le=PG_INT_MAX)
    era_id: Optional[int] = Field(None, ge=PG_INT_MIN, le=PG_INT_MAX)
    scope_key: Optional[str] = Field(None, max_length=100)
    current_index: int = Field(0, ge=0, le=10000)
    tong_so_cau: int = Field(0, ge=0, le=10000)
    question_ids: List[int] = Field(default_factory=list, max_length=500)
    answers: Dict[str, str] = Field(default_factory=dict)


class CommentCreateRequest(BaseModel):
    id_sukien: int = Field(..., ge=PG_INT_MIN, le=PG_INT_MAX)
    id_user: Optional[uuid.UUID] = None
    parent_id: Optional[int] = Field(None, ge=1, le=PG_BIGINT_MAX)
    noi_dung: str = Field(..., min_length=1, max_length=2000)
    ten_hien_thi: Optional[str] = Field(None, max_length=100)


class CommentReplyRequest(BaseModel):
    id_user: Optional[uuid.UUID] = None
    noi_dung: str = Field(..., min_length=1, max_length=2000)
    ten_hien_thi: Optional[str] = Field(None, max_length=100)


class CommentUpdateRequest(BaseModel):
    id_user: Optional[uuid.UUID] = None
    noi_dung: str = Field(..., min_length=1, max_length=2000)


def serialize_quiz_result(r: KetQuaQuiz) -> dict:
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


def serialize_comment(
    c: BinhLuan,
    viewer_user_id: Optional[uuid.UUID] = None,
    replies: Optional[list] = None,
    reply_count: Optional[int] = None,
) -> dict:
    data = {
        "id": c.id,
        "id_sukien": c.id_sukien,
        "id_user": str(c.id_user),
        "parent_id": c.parent_id,
        "reply_to_user_id": str(c.reply_to_user_id) if c.reply_to_user_id else None,
        "reply_to_name": c.reply_to_name,
        "ten_hien_thi": c.ten_hien_thi,
        "noi_dung": c.noi_dung,
        "is_owner": bool(viewer_user_id is not None and c.id_user == viewer_user_id),
        "created_at": c.created_at,
        "updated_at": c.updated_at,
        "thoi_gian_hien_thi": format_relative_time_vi(c.created_at),
    }
    if reply_count is not None:
        data["reply_count"] = reply_count
    if replies is not None:
        data["replies"] = replies
        if reply_count is None:
            data["reply_count"] = len(replies)
    return data


def _resolve_quiz_scope_key(
    loai_quiz: str,
    id_sukien: Optional[int],
    era_id: Optional[int],
    scope_key: Optional[str],
) -> tuple[str, str]:
    normalized_type = (loai_quiz or "").strip().upper()
    if normalized_type not in ("EVENT_QUIZ", "ON_TAP"):
        raise HTTPException(status_code=400, detail="loai_quiz chỉ hỗ trợ 'EVENT_QUIZ' hoặc 'ON_TAP'")
    if normalized_type == "EVENT_QUIZ":
        if id_sukien is None:
            raise HTTPException(status_code=400, detail="id_sukien là bắt buộc khi loai_quiz là 'EVENT_QUIZ'")
        return normalized_type, f"event:{id_sukien}"

    custom_scope = scope_key.strip() if scope_key else ""
    if custom_scope:
        return normalized_type, custom_scope[:100]
    if id_sukien is not None:
        return normalized_type, f"review:event:{id_sukien}"
    if era_id is not None:
        return normalized_type, f"review:era:{era_id}"
    return normalized_type, "review:all"


def _parse_json_list(raw: Optional[str]) -> List[int]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return [int(x) for x in parsed if isinstance(x, int)]
    except (ValueError, TypeError):
        return []


def _parse_json_answers(raw: Optional[str]) -> Dict[str, str]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items()}
    except (ValueError, TypeError):
        pass
    return {}


def _parse_exclude_ids(exclude_ids: Optional[str]) -> List[int]:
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


# 6. API QUIZ LUYỆN TẬP SỰ KIỆN & CÂU HỎI ÔN TẬP TỔNG HỢP 

@router.get("/api/v1/quiz/event/{event_id}", tags=["Quiz (Luyện tập Sự kiện)"])
def get_event_quiz(
    event_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: ID người dùng để trả kèm trạng thái đã làm Quiz"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_quiz_db),
):
    effective_user_id = resolve_optional_user_id(current_user, user_id)

    try:
        questions = (
            db.query(CauHoiQuiz)
            .filter(CauHoiQuiz.id_sukien == event_id)
            .order_by(CauHoiQuiz.id.asc())
            .all()
        )

        user_status = None
        in_progress = None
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

            prog_row = (
                db.query(TienTrinhQuiz)
                .filter(
                    TienTrinhQuiz.id_user == effective_user_id,
                    TienTrinhQuiz.loai_quiz == "EVENT_QUIZ",
                    TienTrinhQuiz.scope_key == f"event:{event_id}",
                )
                .first()
            )
            if prog_row:
                saved_answers = _parse_json_answers(prog_row.answers_json)
                in_progress = {
                    "has_progress": True,
                    "current_index": prog_row.current_index,
                    "answered_count": len(saved_answers),
                    "tong_so_cau": prog_row.tong_so_cau or len(questions),
                    "updated_at": prog_row.updated_at,
                }
            else:
                in_progress = {
                    "has_progress": False,
                    "current_index": 0,
                    "answered_count": 0,
                    "tong_so_cau": len(questions),
                    "updated_at": None,
                }
    except SQLAlchemyError:
        logger.exception("Lỗi đọc cau_hoi_quiz cho event %s", event_id)
        db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Quiz tạm thời không khả dụng")

    return {
        "event_id": event_id,
        "total_questions": len(questions),
        "user_status": user_status,
        "in_progress": in_progress,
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
        # Khi đã nộp bài hoàn tất thì xóa tiến trình làm dở của đúng phiên đó để lần sau làm lại từ câu 1
        _, resolved_scope = _resolve_quiz_scope_key(loai_quiz, req.id_sukien, req.era_id, req.scope_key)
        quiz_db.query(TienTrinhQuiz).filter(
            TienTrinhQuiz.id_user == user_id,
            TienTrinhQuiz.loai_quiz == loai_quiz,
            TienTrinhQuiz.scope_key == resolved_scope,
        ).delete(synchronize_session=False)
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


def _load_quiz_progress_payload(
    actor_id: uuid.UUID,
    loai_quiz: str,
    event_id: Optional[int],
    era_id: Optional[int],
    scope_key: Optional[str],
    include_questions: bool,
    quiz_db: Session,
) -> dict:
    normalized_type, resolved_scope = _resolve_quiz_scope_key(loai_quiz, event_id, era_id, scope_key)
    try:
        row = (
            quiz_db.query(TienTrinhQuiz)
            .filter(
                TienTrinhQuiz.id_user == actor_id,
                TienTrinhQuiz.loai_quiz == normalized_type,
                TienTrinhQuiz.scope_key == resolved_scope,
            )
            .first()
        )
        if not row:
            return {
                "user_id": str(actor_id),
                "has_progress": False,
                "loai_quiz": normalized_type,
                "scope_key": resolved_scope,
                "id_sukien": event_id,
                "era_id": era_id,
                "current_index": 0,
                "tong_so_cau": 0,
                "answered_count": 0,
                "question_ids": [],
                "answers": {},
                "questions": [],
                "updated_at": None,
            }

        qids = _parse_json_list(row.question_ids_json)
        answers = _parse_json_answers(row.answers_json)
        questions_payload = []
        if include_questions:
            model_cls = CauHoiQuiz if normalized_type == "EVENT_QUIZ" else CauHoiOnTap
            if qids:
                q_rows = quiz_db.query(model_cls).filter(model_cls.id.in_(qids)).all()
                q_map = {q.id: serialize_question(q) for q in q_rows}
                questions_payload = [q_map[qid] for qid in qids if qid in q_map]
            elif normalized_type == "EVENT_QUIZ" and row.id_sukien is not None:
                q_rows = (
                    quiz_db.query(CauHoiQuiz)
                    .filter(CauHoiQuiz.id_sukien == row.id_sukien)
                    .order_by(CauHoiQuiz.id.asc())
                    .all()
                )
                questions_payload = [serialize_question(q) for q in q_rows]
                qids = [q.id for q in q_rows]

        return {
            "user_id": str(actor_id),
            "has_progress": True,
            "loai_quiz": normalized_type,
            "scope_key": resolved_scope,
            "id_sukien": row.id_sukien,
            "era_id": row.era_id,
            "current_index": row.current_index,
            "tong_so_cau": row.tong_so_cau or len(qids),
            "answered_count": len(answers),
            "question_ids": qids,
            "answers": answers,
            "questions": questions_payload,
            "updated_at": row.updated_at,
        }
    except SQLAlchemyError:
        logger.exception("Lỗi đọc tien_trinh_quiz cho user %s", actor_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Quiz tạm thời không khả dụng")


@router.put("/api/v1/quiz/progress", tags=["Quiz Results (Tiến độ Quiz)"])
@router.post("/api/v1/quiz/progress", tags=["Quiz Results (Tiến độ Quiz)"])
def save_quiz_progress(
    req: QuizProgressUpsertRequest,
    request: Request,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Lưu tiến độ đang làm Quiz sự kiện hoặc Câu hỏi ôn tập để khôi phục khi người dùng bấm Back."""
    check_rate_limit(request, "quiz_progress_write", max_calls=120, window_sec=60)
    actor_id = resolve_actor_user_id(current_user, req.id_user)
    normalized_type, resolved_scope = _resolve_quiz_scope_key(
        req.loai_quiz, req.id_sukien, req.era_id, req.scope_key
    )

    if req.id_sukien is not None:
        try:
            if not db.query(SuKien.id).filter(SuKien.id == req.id_sukien).first():
                raise HTTPException(status_code=404, detail="Không tìm thấy sự kiện lịch sử tương ứng")
        except HTTPException:
            raise
        except SQLAlchemyError:
            logger.exception("Lỗi xác minh sự kiện %s khi lưu tiến độ quiz", req.id_sukien)
            db.rollback()
            raise HTTPException(status_code=503, detail="Cơ sở dữ liệu sự kiện tạm thời không khả dụng")

    dedup_qids: List[int] = []
    seen_qids = set()
    for qid in req.question_ids:
        if not (PG_INT_MIN <= qid <= PG_INT_MAX):
            raise HTTPException(status_code=400, detail=f"question_ids chứa giá trị không hợp lệ: {qid}")
        if qid not in seen_qids:
            seen_qids.add(qid)
            dedup_qids.append(qid)

    clean_answers: Dict[str, str] = {}
    for raw_qid, raw_ans in req.answers.items():
        key_str = str(raw_qid).strip()
        if not key_str.lstrip("-").isdigit():
            raise HTTPException(status_code=400, detail=f"Khóa câu hỏi không hợp lệ trong answers: '{raw_qid}'")
        val_str = str(raw_ans).strip().upper()
        if val_str not in ("A", "B", "C", "D"):
            raise HTTPException(status_code=400, detail=f"Đáp án không hợp lệ '{raw_ans}', chỉ nhận A/B/C/D")
        clean_answers[key_str] = val_str

    effective_total = req.tong_so_cau if req.tong_so_cau > 0 else len(dedup_qids)
    if effective_total > 0 and req.current_index >= effective_total:
        raise HTTPException(
            status_code=400,
            detail="current_index phải nhỏ hơn tong_so_cau (chỉ số bắt đầu từ 0)",
        )

    qids_json = json.dumps(dedup_qids, ensure_ascii=False)
    answers_json = json.dumps(clean_answers, ensure_ascii=False)
    dialect_name = quiz_db.get_bind().dialect.name

    try:
        if dialect_name == "postgresql":
            stmt = pg_insert(TienTrinhQuiz).values(
                id_user=actor_id,
                loai_quiz=normalized_type,
                scope_key=resolved_scope,
                id_sukien=req.id_sukien,
                era_id=req.era_id,
                current_index=req.current_index,
                tong_so_cau=effective_total,
                question_ids_json=qids_json,
                answers_json=answers_json,
            ).on_conflict_do_update(
                index_elements=["id_user", "loai_quiz", "scope_key"],
                set_={
                    "id_sukien": req.id_sukien,
                    "era_id": req.era_id,
                    "current_index": req.current_index,
                    "tong_so_cau": effective_total,
                    "question_ids_json": qids_json,
                    "answers_json": answers_json,
                    "updated_at": func.now(),
                },
            )
            quiz_db.execute(stmt)
        else:
            existing = (
                quiz_db.query(TienTrinhQuiz)
                .filter(
                    TienTrinhQuiz.id_user == actor_id,
                    TienTrinhQuiz.loai_quiz == normalized_type,
                    TienTrinhQuiz.scope_key == resolved_scope,
                )
                .first()
            )
            if existing:
                existing.id_sukien = req.id_sukien
                existing.era_id = req.era_id
                existing.current_index = req.current_index
                existing.tong_so_cau = effective_total
                existing.question_ids_json = qids_json
                existing.answers_json = answers_json
                existing.updated_at = func.now()
            else:
                quiz_db.add(
                    TienTrinhQuiz(
                        id_user=actor_id,
                        loai_quiz=normalized_type,
                        scope_key=resolved_scope,
                        id_sukien=req.id_sukien,
                        era_id=req.era_id,
                        current_index=req.current_index,
                        tong_so_cau=effective_total,
                        question_ids_json=qids_json,
                        answers_json=answers_json,
                    )
                )
        quiz_db.commit()
    except IntegrityError:
        quiz_db.rollback()
        raise HTTPException(status_code=400, detail="Không thể lưu tiến độ Quiz do lỗi ràng buộc dữ liệu")
    except SQLAlchemyError:
        logger.exception("Lỗi lưu tien_trinh_quiz cho user %s", actor_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Quiz tạm thời không khả dụng")

    return {
        "message": "Đã lưu tiến trình làm Quiz",
        "user_id": str(actor_id),
        "loai_quiz": normalized_type,
        "scope_key": resolved_scope,
        "id_sukien": req.id_sukien,
        "era_id": req.era_id,
        "current_index": req.current_index,
        "tong_so_cau": effective_total,
        "answered_count": len(clean_answers),
        "question_ids": dedup_qids,
        "answers": clean_answers,
    }


@router.get("/api/v1/quiz/progress", tags=["Quiz Results (Tiến độ Quiz)"])
def get_my_quiz_progress(
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: phải khớp Bearer token nếu truyền"),
    loai_quiz: str = Query("EVENT_QUIZ", max_length=30),
    event_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX),
    era_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX),
    scope_key: Optional[str] = Query(None, max_length=100),
    include_questions: bool = Query(True, description="Trả kèm danh sách câu hỏi đúng theo thứ tự phiên làm dở"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    actor_id = resolve_actor_user_id(current_user, user_id)
    return _load_quiz_progress_payload(
        actor_id, loai_quiz, event_id, era_id, scope_key, include_questions, quiz_db
    )


@router.get("/api/v1/quiz/progress/{user_id}", tags=["Quiz Results (Tiến độ Quiz)"])
def get_user_quiz_progress(
    user_id: uuid.UUID,
    loai_quiz: str = Query("EVENT_QUIZ", max_length=30),
    event_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX),
    era_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX),
    scope_key: Optional[str] = Query(None, max_length=100),
    include_questions: bool = Query(True, description="Trả kèm danh sách câu hỏi đúng theo thứ tự phiên làm dở"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    actor_id = resolve_actor_user_id(current_user, user_id)
    return _load_quiz_progress_payload(
        actor_id, loai_quiz, event_id, era_id, scope_key, include_questions, quiz_db
    )


@router.delete("/api/v1/quiz/progress", tags=["Quiz Results (Tiến độ Quiz)"])
def reset_quiz_progress(
    request: Request,
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: phải khớp Bearer token nếu truyền"),
    loai_quiz: str = Query("EVENT_QUIZ", max_length=30),
    event_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX),
    era_id: Optional[int] = Query(None, ge=PG_INT_MIN, le=PG_INT_MAX),
    scope_key: Optional[str] = Query(None, max_length=100),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    check_rate_limit(request, "quiz_progress_write", max_calls=120, window_sec=60)
    actor_id = resolve_actor_user_id(current_user, user_id)
    normalized_type, resolved_scope = _resolve_quiz_scope_key(loai_quiz, event_id, era_id, scope_key)

    try:
        deleted = (
            quiz_db.query(TienTrinhQuiz)
            .filter(
                TienTrinhQuiz.id_user == actor_id,
                TienTrinhQuiz.loai_quiz == normalized_type,
                TienTrinhQuiz.scope_key == resolved_scope,
            )
            .delete(synchronize_session=False)
        )
        quiz_db.commit()
    except SQLAlchemyError:
        logger.exception("Lỗi xóa tien_trinh_quiz cho user %s", actor_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Quiz tạm thời không khả dụng")

    return {
        "message": "Đã đặt lại tiến trình làm Quiz",
        "deleted": bool(deleted),
        "loai_quiz": normalized_type,
        "scope_key": resolved_scope,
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

    root_ids = [c.id for c in recent_rows if c.parent_id is None]
    reply_counts = {}
    if root_ids:
        try:
            cnt_rows = (
                quiz_db.query(BinhLuan.parent_id, func.count(BinhLuan.id))
                .filter(BinhLuan.parent_id.in_(root_ids))
                .group_by(BinhLuan.parent_id)
                .all()
            )
            reply_counts = {r[0]: int(r[1]) for r in cnt_rows}
        except SQLAlchemyError:
            logger.warning("Không thể đếm số reply trên diễn đàn", exc_info=True)
            quiz_db.rollback()

    recent_comments = []
    for c in recent_rows:
        rc = reply_counts.get(c.id, 0) if c.parent_id is None else None
        item = serialize_comment(c, viewer_user_id=viewer_id, reply_count=rc)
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


def _find_comment_page_in_event(quiz_db: Session, event_id: int, target_comment: BinhLuan, limit: int) -> tuple[int, int]:
    root_id = target_comment.parent_id if target_comment.parent_id is not None else target_comment.id
    ordered_root_ids = [
        row[0]
        for row in (
            quiz_db.query(BinhLuan.id)
            .filter(BinhLuan.id_sukien == event_id, BinhLuan.parent_id.is_(None))
            .order_by(BinhLuan.created_at.desc(), BinhLuan.id.desc())
            .all()
        )
    ]
    try:
        idx = ordered_root_ids.index(root_id)
    except ValueError:
        idx = 0
    return root_id, (idx // limit) + 1


@router.get("/api/v1/comments/event/{event_id}", tags=["Comments (Diễn đàn Bình luận)"])
def get_event_comments(
    event_id: int = Path(..., ge=PG_INT_MIN, le=PG_INT_MAX),
    page: int = Query(1, ge=1, le=10000, description="Trang hiện tại (bắt đầu từ 1)"),
    limit: int = Query(20, ge=1, le=100, description="Số bình luận gốc mỗi trang"),
    focus_comment_id: Optional[int] = Query(
        None, ge=1, le=PG_BIGINT_MAX,
        description="Tùy chọn: tự nhảy tới trang chứa bình luận/reply được bấm từ thông báo",
    ),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    viewer_id = current_user.id if current_user is not None else None
    focused_info = None
    effective_page = page

    try:
        if focus_comment_id is not None:
            target_comment = (
                quiz_db.query(BinhLuan)
                .filter(BinhLuan.id == focus_comment_id, BinhLuan.id_sukien == event_id)
                .first()
            )
            if target_comment is not None:
                root_id, effective_page = _find_comment_page_in_event(quiz_db, event_id, target_comment, limit)
                focused_info = {
                    "comment_id": focus_comment_id,
                    "parent_comment_id": root_id,
                    "page": effective_page,
                }

        root_query = quiz_db.query(BinhLuan).filter(
            BinhLuan.id_sukien == event_id,
            BinhLuan.parent_id.is_(None),
        )
        total_root_comments = root_query.count()
        total_comments = (
            quiz_db.query(func.count(BinhLuan.id))
            .filter(BinhLuan.id_sukien == event_id)
            .scalar()
            or 0
        )

        offset = (effective_page - 1) * limit
        root_rows = (
            root_query.order_by(BinhLuan.created_at.desc(), BinhLuan.id.desc())
            .offset(offset)
            .limit(limit)
            .all()
        )

        replies_by_parent: Dict[int, List[BinhLuan]] = {}
        root_ids = [r.id for r in root_rows]
        if root_ids:
            reply_rows = (
                quiz_db.query(BinhLuan)
                .filter(BinhLuan.parent_id.in_(root_ids))
                .order_by(BinhLuan.created_at.asc(), BinhLuan.id.asc())
                .all()
            )
            for rep in reply_rows:
                replies_by_parent.setdefault(rep.parent_id, []).append(rep)
    except SQLAlchemyError:
        logger.exception("Lỗi đọc bình luận sự kiện %s", event_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Diễn đàn tạm thời không khả dụng")

    serialized_comments = []
    for root in root_rows:
        child_list = [serialize_comment(rep, viewer_user_id=viewer_id) for rep in replies_by_parent.get(root.id, [])]
        serialized_comments.append(
            serialize_comment(root, viewer_user_id=viewer_id, replies=child_list)
        )

    return {
        "event_id": event_id,
        "page": effective_page,
        "limit": limit,
        "total_root_comments": total_root_comments,
        "total_comments": int(total_comments),
        "has_more": (offset + len(root_rows)) < total_root_comments,
        "focused_comment": focused_info,
        "comments": serialized_comments,
    }


@router.get("/api/v1/comments/{comment_id}/location", tags=["Comments (Diễn đàn Bình luận)"])
def get_comment_location(
    comment_id: int = Path(..., ge=1, le=PG_BIGINT_MAX),
    limit: int = Query(20, ge=1, le=100),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Xác định sự kiện, bình luận gốc và trang chứa bình luận để FE điều hướng từ thông báo."""
    try:
        comment = quiz_db.query(BinhLuan).filter(BinhLuan.id == comment_id).first()
        if not comment:
            raise HTTPException(status_code=404, detail="Không tìm thấy bình luận")
        root_id, resolved_page = _find_comment_page_in_event(quiz_db, comment.id_sukien, comment, limit)
    except HTTPException:
        raise
    except SQLAlchemyError:
        logger.exception("Lỗi tìm vị trí bình luận %s", comment_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Diễn đàn tạm thời không khả dụng")

    return {
        "event_id": comment.id_sukien,
        "parent_comment_id": root_id,
        "comment_id": comment.id,
        "page": resolved_page,
        "limit": limit,
    }


def _create_comment_or_reply(
    *,
    event_id: Optional[int],
    parent_id: Optional[int],
    raw_user_id: Optional[uuid.UUID],
    raw_content: str,
    raw_display_name: Optional[str],
    request: Request,
    current_user: Optional[User],
    db: Session,
    quiz_db: Session,
) -> dict:
    check_rate_limit(request, "comments_create", max_calls=20, window_sec=60)
    user_id = resolve_actor_user_id(current_user, raw_user_id, require_db_user=db)

    clean_content = raw_content.strip()
    if not clean_content:
        raise HTTPException(status_code=400, detail="Nội dung bình luận không được để trống")

    target_comment = None
    effective_event_id = event_id
    if parent_id is not None:
        try:
            target_comment = quiz_db.query(BinhLuan).filter(BinhLuan.id == parent_id).first()
        except SQLAlchemyError:
            logger.exception("Lỗi đọc bình luận cha %s", parent_id)
            quiz_db.rollback()
            raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Diễn đàn tạm thời không khả dụng")
        if not target_comment:
            raise HTTPException(status_code=404, detail="Không tìm thấy bình luận cần trả lời")
        if effective_event_id is not None and target_comment.id_sukien != effective_event_id:
            raise HTTPException(status_code=400, detail="Bình luận được trả lời không thuộc sự kiện này")
        effective_event_id = target_comment.id_sukien

    if effective_event_id is None:
        raise HTTPException(status_code=400, detail="Thiếu id_sukien")

    try:
        if not db.query(SuKien.id).filter(SuKien.id == effective_event_id).first():
            raise HTTPException(status_code=404, detail="Không tìm thấy sự kiện lịch sử để bình luận")
        author = current_user or db.query(User).filter(User.id == user_id).first()
    except HTTPException:
        raise
    except SQLAlchemyError:
        logger.exception("Lỗi kiểm tra sự kiện %s trước khi tạo bình luận", effective_event_id)
        db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu sự kiện tạm thời không khả dụng")

    fallback_name = (author.ho_ten or author.username) if author else "Người dùng"
    display_name = (raw_display_name.strip() if raw_display_name else None) or fallback_name
    display_name = display_name[:100]

    # Gom 2 cấp: nếu reply vào một reply con thì gắn parent_id về bình luận gốc cấp 1
    root_parent_id = None
    reply_to_user_id = None
    reply_to_name = None
    if target_comment is not None:
        root_parent_id = target_comment.parent_id if target_comment.parent_id is not None else target_comment.id
        reply_to_user_id = target_comment.id_user
        reply_to_name = (target_comment.ten_hien_thi or "Người dùng")[:100]

    comment = BinhLuan(
        id_sukien=effective_event_id,
        id_user=user_id,
        parent_id=root_parent_id,
        reply_to_user_id=reply_to_user_id,
        reply_to_name=reply_to_name,
        ten_hien_thi=display_name,
        noi_dung=clean_content,
    )
    quiz_db.add(comment)
    try:
        quiz_db.flush()
        # Tạo thông báo nếu đang reply bình luận của người dùng khác
        if target_comment is not None and target_comment.id_user != user_id:
            quiz_db.add(
                ThongBao(
                    id_user_nhan=target_comment.id_user,
                    id_user_gui=user_id,
                    ten_nguoi_gui=display_name,
                    loai="COMMENT_REPLY",
                    id_sukien=effective_event_id,
                    id_binh_luan_goc=root_parent_id,
                    id_binh_luan_reply=comment.id,
                    noi_dung_binh_luan=clean_content,
                    da_doc=False,
                )
            )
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
        "message": "Trả lời bình luận thành công" if root_parent_id is not None else "Đăng bình luận thành công",
        "comment": serialize_comment(comment, viewer_user_id=user_id),
    }


@router.post("/api/v1/comments", status_code=status.HTTP_201_CREATED, tags=["Comments (Diễn đàn Bình luận)"])
def create_comment(
    req: CommentCreateRequest,
    request: Request,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    return _create_comment_or_reply(
        event_id=req.id_sukien,
        parent_id=req.parent_id,
        raw_user_id=req.id_user,
        raw_content=req.noi_dung,
        raw_display_name=req.ten_hien_thi,
        request=request,
        current_user=current_user,
        db=db,
        quiz_db=quiz_db,
    )


@router.post("/api/v1/comments/{comment_id}/reply", status_code=status.HTTP_201_CREATED, tags=["Comments (Diễn đàn Bình luận)"])
def reply_to_comment(
    req: CommentReplyRequest,
    request: Request,
    comment_id: int = Path(..., ge=1, le=PG_BIGINT_MAX),
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
    quiz_db: Session = Depends(get_quiz_db),
):
    """Trả lời một bình luận bất kỳ (tự động gom về thread 2 cấp và tạo thông báo cho người được reply)."""
    return _create_comment_or_reply(
        event_id=None,
        parent_id=comment_id,
        raw_user_id=req.id_user,
        raw_content=req.noi_dung,
        raw_display_name=req.ten_hien_thi,
        request=request,
        current_user=current_user,
        db=db,
        quiz_db=quiz_db,
    )


@router.put("/api/v1/comments/{comment_id}", tags=["Comments (Diễn đàn Bình luận)"])
@router.patch("/api/v1/comments/{comment_id}", tags=["Comments (Diễn đàn Bình luận)"])
def update_comment(
    req: CommentUpdateRequest,
    request: Request,
    comment_id: int = Path(..., ge=1, le=PG_BIGINT_MAX),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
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
        quiz_db.query(ThongBao).filter(ThongBao.id_binh_luan_reply == comment_id).update(
            {ThongBao.noi_dung_binh_luan: clean_content},
            synchronize_session=False,
        )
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
    comment_id: int = Path(..., ge=1, le=PG_BIGINT_MAX),
    user_id: Optional[uuid.UUID] = Query(None, description="Tùy chọn: phải khớp chủ tài khoản từ Bearer token"),
    current_user: Optional[User] = Depends(get_optional_current_user),
    quiz_db: Session = Depends(get_quiz_db),
):
    check_rate_limit(request, "comments_delete", max_calls=20, window_sec=60)
    actor_id = resolve_actor_user_id(current_user, user_id)
    is_admin = bool(current_user is not None and (current_user.role or "").upper() == "ADMIN")

    try:
        comment = quiz_db.query(BinhLuan).filter(BinhLuan.id == comment_id).first()
        if not comment:
            raise HTTPException(status_code=404, detail="Không tìm thấy bình luận")
        if comment.id_user != actor_id and not is_admin:
            raise HTTPException(status_code=403, detail="Bạn không có quyền xóa bình luận này")

        quiz_db.query(ThongBao).filter(
            or_(
                ThongBao.id_binh_luan_goc == comment_id,
                ThongBao.id_binh_luan_reply == comment_id,
            )
        ).delete(synchronize_session=False)
        quiz_db.query(BinhLuan).filter(BinhLuan.parent_id == comment_id).delete(synchronize_session=False)
        quiz_db.delete(comment)
        quiz_db.commit()
    except HTTPException:
        raise
    except SQLAlchemyError:
        logger.exception("Lỗi xóa bình luận %s", comment_id)
        quiz_db.rollback()
        raise HTTPException(status_code=503, detail="Cơ sở dữ liệu Diễn đàn tạm thời không khả dụng")
    return {"message": "Đã xóa bình luận thành công", "deleted_id": comment_id}
