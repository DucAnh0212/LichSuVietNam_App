"""Script rà soát và dọn sạch dữ liệu bảng su_kien + lien_ket_su_kien trên DB 1 (Core).

Mặc định chạy ở chế độ --dry-run (chỉ đọc và in báo cáo, KHÔNG ghi vào DB).
Khi chạy --apply, script tự động sao lưu JSON các bản ghi bị sửa/xóa vào be/etl/backups/ trước khi commit.

Ví dụ:
    be\\venv\\Scripts\\python.exe be\\etl\\audit_clean_events.py --dry-run
    be\\venv\\Scripts\\python.exe be\\etl\\audit_clean_events.py --apply
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from typing import Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from sqlalchemy.orm import Session, sessionmaker

from database_config import GiaiDoanLichSu, LienKetSuKien, Media, SuKien, TienTrinhDoc, engine
from etl.crawl_wiki import (
    extract_title_year_constraint,
    find_era_id,
    is_offtopic_contemporary_title,
)
from etl.data_cleaner import parse_historical_date

# Danh sách chuẩn hóa đích danh cho các sự kiện nổi tiếng bị parser cũ bắt sai năm (khóa viết thường)
CURATED_EVENT_DATE_FIXES: dict[str, tuple[int, Optional[int], Optional[int]]] = {
    "thảm sát đắk sơn": (1967, 12, 5),
}


def normalize_link_direction(src_year: int, dst_year: int) -> str:
    """Chuẩn hóa loại liên kết nhân-quả tất định theo thứ tự mốc năm."""
    if dst_year < src_year:
        return "TIEN_DE"
    if dst_year > src_year:
        return "KET_QUA"
    return "DONG_THOI"


def detect_event_date_fix(
    title: str,
    current_year: int,
    current_month: Optional[int],
    current_day: Optional[int],
    summary: Optional[str] = None,
) -> Optional[dict]:
    """Phát hiện bản ghi su_kien bị lệch năm so với tiêu đề (YYYY), danh sách chuẩn hóa hoặc đoạn tóm tắt."""
    clean_title = (title or "").strip()
    lowered = clean_title.lower()

    # 1. Ưu tiên danh sách chuẩn hóa đích danh (VD: Thảm sát Đắk Sơn (200) -> 5/12/1967)
    curated = CURATED_EVENT_DATE_FIXES.get(lowered)
    if curated is not None:
        fix_y, fix_m, fix_d = curated
        if (current_year, current_month, current_day) != (fix_y, fix_m, fix_d):
            return {
                "reason": "curated_date_fix",
                "new_year": fix_y,
                "new_month": fix_m,
                "new_day": fix_d,
            }
        return None

    # 2. Đối chiếu năm rõ ràng trong tiêu đề: (YYYY), (YYYY–YYYY), hoặc năm đứng cuối tiêu đề
    min_y, max_y = extract_title_year_constraint(clean_title)
    if min_y is not None and max_y is not None:
        if not (min_y <= current_year <= max_y):
            target_year = min_y
            new_m, new_d = None, None
            if summary:
                s_y, s_m, s_d = parse_historical_date(summary[:350], default_year=target_year)
                if s_y == target_year and s_m is not None:
                    new_m, new_d = s_m, s_d
            return {
                "reason": f"title_year_mismatch({min_y}..{max_y})",
                "new_year": target_year,
                "new_month": new_m,
                "new_day": new_d,
            }
        return None

    # 3. Bắt lỗi parser cũ nhận nhầm số lượng thương vong/quân số thành năm < 900 trên sự kiện cận/hiện đại
    if 0 < current_year < 900 and summary:
        s_y, s_m, s_d = parse_historical_date(summary[:350])
        if s_y is not None and s_y >= 1000 and s_y != current_year:
            return {
                "reason": f"summary_year_recovery({current_year}->{s_y})",
                "new_year": s_y,
                "new_month": s_m,
                "new_day": s_d,
            }

    return None


def audit_and_clean_db(
    db: Session,
    apply: bool = False,
    backup_path: Optional[str] = None,
) -> dict:
    """Rà soát (và tùy chọn áp dụng) sửa năm lệch, xóa bài thời sự lạc tông, cập nhật giai đoạn và chiều liên kết."""
    eras = (
        db.query(GiaiDoanLichSu)
        .order_by(GiaiDoanLichSu.nam_bat_dau.asc(), GiaiDoanLichSu.id.asc())
        .all()
    )
    events = db.query(SuKien).order_by(SuKien.id.asc()).all()

    delete_candidates: list[dict] = []
    date_fixes: list[dict] = []
    era_fixes: list[dict] = []
    deleted_ids: set[int] = set()
    effective_years: dict[int, int] = {}

    for ev in events:
        fix = detect_event_date_fix(
            title=ev.ten_sukien,
            current_year=ev.nam_dien_ra,
            current_month=ev.thang_dien_ra,
            current_day=ev.ngay_dien_ra,
            summary=ev.noi_dung_tom_tat,
        )
        eff_y = fix["new_year"] if fix else ev.nam_dien_ra
        eff_m = fix["new_month"] if fix else ev.thang_dien_ra
        eff_d = fix["new_day"] if fix else ev.ngay_dien_ra

        offtopic_reason = is_offtopic_contemporary_title(ev.ten_sukien, eff_y)
        if offtopic_reason:
            deleted_ids.add(ev.id)
            delete_candidates.append(
                {
                    "id": ev.id,
                    "ten_sukien": ev.ten_sukien,
                    "nam_dien_ra": ev.nam_dien_ra,
                    "thang_dien_ra": ev.thang_dien_ra,
                    "ngay_dien_ra": ev.ngay_dien_ra,
                    "id_giai_doan": ev.id_giai_doan,
                    "reason": offtopic_reason,
                }
            )
            continue

        effective_years[ev.id] = eff_y
        if fix:
            date_fixes.append(
                {
                    "id": ev.id,
                    "ten_sukien": ev.ten_sukien,
                    "old": {
                        "nam_dien_ra": ev.nam_dien_ra,
                        "thang_dien_ra": ev.thang_dien_ra,
                        "ngay_dien_ra": ev.ngay_dien_ra,
                    },
                    "new": {
                        "nam_dien_ra": eff_y,
                        "thang_dien_ra": eff_m,
                        "ngay_dien_ra": eff_d,
                    },
                    "reason": fix["reason"],
                }
            )
            if apply:
                ev.nam_dien_ra = eff_y
                ev.thang_dien_ra = eff_m
                ev.ngay_dien_ra = eff_d

        if eras:
            expected_era_id = find_era_id(eff_y, eras, month=eff_m, day=eff_d)
            if expected_era_id is not None and ev.id_giai_doan != expected_era_id:
                era_fixes.append(
                    {
                        "id": ev.id,
                        "ten_sukien": ev.ten_sukien,
                        "nam_dien_ra": eff_y,
                        "old_era_id": ev.id_giai_doan,
                        "new_era_id": expected_era_id,
                    }
                )
                if apply:
                    ev.id_giai_doan = expected_era_id

    links = db.query(LienKetSuKien).all()
    link_fixes: list[dict] = []
    for lk in links:
        if lk.id_sukien_goc in deleted_ids or lk.id_sukien_lien_quan in deleted_ids:
            continue
        src_y = effective_years.get(lk.id_sukien_goc)
        dst_y = effective_years.get(lk.id_sukien_lien_quan)
        if src_y is None or dst_y is None:
            continue
        expected_type = normalize_link_direction(src_y, dst_y)
        if lk.loai_lien_ket != expected_type:
            link_fixes.append(
                {
                    "id_sukien_goc": lk.id_sukien_goc,
                    "id_sukien_lien_quan": lk.id_sukien_lien_quan,
                    "old_type": lk.loai_lien_ket,
                    "new_type": expected_type,
                }
            )
            if apply:
                lk.loai_lien_ket = expected_type

    report = {
        "mode": "apply" if apply else "dry_run",
        "checked_events": len(events),
        "checked_links": len(links),
        "date_fixes_count": len(date_fixes),
        "era_fixes_count": len(era_fixes),
        "offtopic_deletes_count": len(delete_candidates),
        "link_fixes_count": len(link_fixes),
        "date_fixes": date_fixes,
        "era_fixes": era_fixes,
        "offtopic_deletes": delete_candidates,
        "link_fixes": link_fixes,
    }

    if apply:
        if backup_path:
            os.makedirs(os.path.dirname(backup_path), exist_ok=True)
            with open(backup_path, "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=2)

        if deleted_ids:
            db.query(LienKetSuKien).filter(
                (LienKetSuKien.id_sukien_goc.in_(deleted_ids))
                | (LienKetSuKien.id_sukien_lien_quan.in_(deleted_ids))
            ).delete(synchronize_session=False)
            db.query(Media).filter(Media.id_sukien.in_(deleted_ids)).delete(synchronize_session=False)
            db.query(TienTrinhDoc).filter(TienTrinhDoc.id_sukien.in_(deleted_ids)).delete(synchronize_session=False)
            db.query(SuKien).filter(SuKien.id.in_(deleted_ids)).delete(synchronize_session=False)

        db.commit()

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Rà soát & chuẩn hóa năm, thời kỳ, bài lạc tông và liên kết trên DB 1.")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Ghi thay đổi thật vào DB 1 (mặc định là --dry-run chỉ in báo cáo).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ rà soát và in báo cáo (mặc định).",
    )
    args = parser.parse_args()
    do_apply = bool(args.apply and not args.dry_run)

    backup_file = None
    if do_apply:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup_file = os.path.join(BASE_DIR, "etl", "backups", f"audit_backup_{stamp}.json")

    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()
    try:
        report = audit_and_clean_db(db, apply=do_apply, backup_path=backup_file)
        print(f"=== AUDIT DB 1 ({report['mode'].upper()}) ===")
        print(f"Tổng sự kiện đã rà: {report['checked_events']} | Tổng liên kết: {report['checked_links']}")
        print(
            f"Sửa năm: {report['date_fixes_count']} | Cập nhật giai đoạn: {report['era_fixes_count']} | "
            f"Bài thời sự lạc tông: {report['offtopic_deletes_count']} | Chuẩn hóa chiều liên kết: {report['link_fixes_count']}"
        )
        for item in report["date_fixes"][:25]:
            print(
                f"  [DATE] #{item['id']} {item['ten_sukien']}: "
                f"{item['old']['nam_dien_ra']} -> {item['new']['nam_dien_ra']} ({item['reason']})"
            )
        for item in report["offtopic_deletes"][:25]:
            print(f"  [DELETE] #{item['id']} ({item['nam_dien_ra']}) {item['ten_sukien']} [{item['reason']}]")
        if backup_file:
            print(f"Đã lưu báo cáo sao lưu tại: {backup_file}")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
