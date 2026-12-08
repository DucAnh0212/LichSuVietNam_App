import argparse
import json
import os
import sys
from datetime import datetime, timezone
from typing import Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from sqlalchemy import create_engine, tuple_
from sqlalchemy.orm import Session, sessionmaker

from database_config import DATABASE_URL, GiaiDoanLichSu, LienKetSuKien, Media, SuKien, TienTrinhDoc
from etl.crawl_wiki import (
    extract_title_year_constraint,
    find_era_id,
    is_offtopic_contemporary_title,
)
from etl.data_cleaner import parse_historical_date

# Danh sách chuẩn hóa đích danh cho các sự kiện nổi tiếng bị parser cũ bắt sai năm (khóa viết thường)
CURATED_EVENT_DATE_FIXES: dict[str, tuple[int, Optional[int], Optional[int]]] = {
    "thảm sát đắk sơn": (1967, 12, 5),
    "bộ chỉ huy quân sự hàn quốc tại việt nam": (1965, 9, 25),
    "quần thể di tích tây sơn thượng đạo": (1771, None, None),
}


def normalize_link_direction(src_year: int, dst_year: int) -> str:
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
    eras = (
        db.query(GiaiDoanLichSu)
        .order_by(GiaiDoanLichSu.nam_bat_dau.asc(), GiaiDoanLichSu.id.asc())
        .all()
    )
    # Chỉ đọc đúng 7 cột gọn nhẹ (không tải noi_dung_chi_tiet và không tạo ORM object thừa)
    events = (
        db.query(
            SuKien.id,
            SuKien.id_giai_doan,
            SuKien.ten_sukien,
            SuKien.nam_dien_ra,
            SuKien.thang_dien_ra,
            SuKien.ngay_dien_ra,
            SuKien.noi_dung_tom_tat,
        )
        .order_by(SuKien.id.asc())
        .all()
    )

    delete_candidates: list[dict] = []
    date_fixes: list[dict] = []
    era_fixes: list[dict] = []
    event_updates: list[dict] = []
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
        row_patch: dict = {"id": ev.id}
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
            row_patch["nam_dien_ra"] = eff_y
            row_patch["thang_dien_ra"] = eff_m
            row_patch["ngay_dien_ra"] = eff_d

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
                row_patch["id_giai_doan"] = expected_era_id

        if len(row_patch) > 1:
            event_updates.append(row_patch)

    # Đọc lien_ket_su_kien dạng tuple nhẹ thay vì nạp hàng chục nghìn ORM object
    links = db.query(
        LienKetSuKien.id_sukien_goc,
        LienKetSuKien.id_sukien_lien_quan,
        LienKetSuKien.loai_lien_ket,
    ).all()
    link_fixes: list[dict] = []
    link_pairs_by_type: dict[str, list[tuple[int, int]]] = {
        "TIEN_DE": [],
        "KET_QUA": [],
        "DONG_THOI": [],
    }
    for src_id, dst_id, old_type in links:
        if src_id in deleted_ids or dst_id in deleted_ids:
            continue
        src_y = effective_years.get(src_id)
        dst_y = effective_years.get(dst_id)
        if src_y is None or dst_y is None:
            continue
        expected_type = normalize_link_direction(src_y, dst_y)
        if old_type != expected_type:
            link_fixes.append(
                {
                    "id_sukien_goc": src_id,
                    "id_sukien_lien_quan": dst_id,
                    "old_type": old_type,
                    "new_type": expected_type,
                }
            )
            link_pairs_by_type[expected_type].append((src_id, dst_id))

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

        if event_updates:
            db.bulk_update_mappings(SuKien, event_updates)

        # Cập nhật liên kết theo lô 500 cặp/lệnh (giảm hàng nghìn round-trip xuống ~20 lệnh qua mạng WAN)
        pair_key = tuple_(LienKetSuKien.id_sukien_goc, LienKetSuKien.id_sukien_lien_quan)
        for target_type, pairs in link_pairs_by_type.items():
            for i in range(0, len(pairs), 500):
                batch = pairs[i : i + 500]
                db.query(LienKetSuKien).filter(pair_key.in_(batch)).update(
                    {LienKetSuKien.loai_lien_ket: target_type},
                    synchronize_session=False,
                )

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
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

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
    parser.add_argument(
        "--show-all",
        action="store_true",
        help="In toàn bộ danh sách chi tiết thay vì cắt gọn 50 dòng đầu.",
    )
    args = parser.parse_args()
    do_apply = bool(args.apply and not args.dry_run)

    backup_file = None
    if do_apply:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup_file = os.path.join(BASE_DIR, "etl", "backups", f"audit_backup_{stamp}.json")

    mode_label = "APPLY" if do_apply else "DRY-RUN"
    print(f"[{mode_label}] Đang kết nối DB 1 và rà soát su_kien + lien_ket_su_kien...", flush=True)

    connect_args = {"connect_timeout": 15} if DATABASE_URL.startswith("postgresql") else {}
    cli_engine = create_engine(DATABASE_URL, pool_pre_ping=True, connect_args=connect_args)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cli_engine)
    db = SessionLocal()
    try:
        report = audit_and_clean_db(db, apply=do_apply, backup_path=backup_file)
        print(f"=== AUDIT DB 1 ({report['mode'].upper()}) ===", flush=True)
        print(f"Tổng sự kiện đã rà: {report['checked_events']} | Tổng liên kết: {report['checked_links']}", flush=True)
        print(
            f"Sửa năm: {report['date_fixes_count']} | Cập nhật giai đoạn: {report['era_fixes_count']} | "
            f"Bài thời sự lạc tông: {report['offtopic_deletes_count']} | Chuẩn hóa chiều liên kết: {report['link_fixes_count']}",
            flush=True,
        )
        cap = None if args.show_all else 50
        for item in report["date_fixes"][:cap]:
            print(
                f"  [DATE] #{item['id']} {item['ten_sukien']}: "
                f"{item['old']['nam_dien_ra']} -> {item['new']['nam_dien_ra']} ({item['reason']})",
                flush=True,
            )
        for item in report["era_fixes"][:cap]:
            print(
                f"  [ERA] #{item['id']} ({item['nam_dien_ra']}) {item['ten_sukien']}: "
                f"era {item['old_era_id']} -> {item['new_era_id']}",
                flush=True,
            )
        for item in report["offtopic_deletes"][:cap]:
            print(f"  [DELETE] #{item['id']} ({item['nam_dien_ra']}) {item['ten_sukien']} [{item['reason']}]", flush=True)
        if not args.show_all and (
            len(report["date_fixes"]) > 50 or len(report["era_fixes"]) > 50 or len(report["offtopic_deletes"]) > 50
        ):
            print("  (Chạy thêm --show-all để xem toàn bộ danh sách)", flush=True)
        if backup_file:
            print(f"Đã lưu báo cáo sao lưu tại: {backup_file}", flush=True)
    except Exception as exc:
        db.rollback()
        print(f"[LỖI] Không thể hoàn tất audit DB 1: {exc}", file=sys.stderr, flush=True)
        raise
    finally:
        db.close()
        cli_engine.dispose()


if __name__ == "__main__":
    main()
