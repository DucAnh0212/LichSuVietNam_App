"""Script sửa cờ is_thumbnail (xóa link 404 chết) và tải bù ảnh đại diện cho sự kiện thiếu ảnh trên DB 1.

Mặc định chạy ở chế độ --dry-run (chỉ kiểm tra và in báo cáo, KHÔNG ghi vào DB/Cloudinary).

Ví dụ:
    be\\venv\\Scripts\\python.exe be\\etl\\backfill_images.py --dry-run
    be\\venv\\Scripts\\python.exe be\\etl\\backfill_images.py --apply --repair-only
    be\\venv\\Scripts\\python.exe be\\etl\\backfill_images.py --apply --limit 100
    be\\venv\\Scripts\\python.exe be\\etl\\backfill_images.py --apply
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import sys
import time
from typing import Optional

import requests
from bs4 import BeautifulSoup

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from sqlalchemy import create_engine, exists
from sqlalchemy.orm import Session, sessionmaker

from database_config import DATABASE_URL, Media, SuKien
from etl.cloud_helper import build_event_image_id
from etl.crawl_wiki import (
    HEADERS,
    WIKI_API_URL,
    is_valid_content_image,
    is_valid_image_url,
    safe_download_image_bytes,
    upload_image_to_cloudinary_strict,
)


def check_url_is_404(url: str, timeout: int = 8) -> bool:
    """Trả về True chỉ khi máy chủ xác nhận rõ ràng HTTP 404/410 (không xóa nhầm khi mạng chập chờn)."""
    try:
        resp = requests.head(url, timeout=timeout, allow_redirects=True)
        return resp.status_code in (404, 410)
    except Exception:
        return False


def repair_existing_thumbnails(
    db: Session,
    *,
    check_404: bool = True,
    apply: bool = False,
) -> dict:
    """Xóa các dòng thumbnail 404 chết và bật is_thumbnail=True cho ảnh đầu tiên của mọi sự kiện đã có IMAGE."""
    rows = (
        db.query(Media.id, Media.id_sukien, Media.is_thumbnail, Media.url_link)
        .filter(Media.loai_media == "IMAGE")
        .order_by(Media.id_sukien.asc(), Media.id.asc())
        .all()
    )

    dead_ids: list[int] = []
    dead_id_set: set[int] = set()
    if check_404:
        thumb_rows = [r for r in rows if r.is_thumbnail]
        if thumb_rows:
            with ThreadPoolExecutor(max_workers=12) as pool:
                results = pool.map(lambda r: (r.id, check_url_is_404(r.url_link)), thumb_rows)
                for row_id, is_dead in results:
                    if is_dead:
                        dead_ids.append(row_id)
                        dead_id_set.add(row_id)

    by_event: dict[int, list] = {}
    for row in rows:
        if row.id in dead_id_set:
            continue
        by_event.setdefault(row.id_sukien, []).append(row)

    promote_ids: list[int] = []
    already_ok = 0
    for ev_id, ev_imgs in by_event.items():
        if any(r.is_thumbnail for r in ev_imgs):
            already_ok += 1
        else:
            # Ưu tiên ảnh có id nhỏ nhất (img1) làm ảnh bìa chính
            promote_ids.append(ev_imgs[0].id)

    if apply:
        if dead_ids:
            db.query(Media).filter(Media.id.in_(dead_ids)).delete(synchronize_session=False)
        if promote_ids:
            for i in range(0, len(promote_ids), 500):
                batch = promote_ids[i : i + 500]
                db.query(Media).filter(Media.id.in_(batch)).update(
                    {Media.is_thumbnail: True},
                    synchronize_session=False,
                )
        db.commit()

    return {
        "events_with_images": len(by_event),
        "already_has_thumbnail": already_ok,
        "dead_404_deleted": len(dead_ids),
        "dead_404_ids": dead_ids,
        "thumbnails_promoted": len(promote_ids),
    }


def fetch_pageimages_batch(titles: list[str], chunk_size: int = 50) -> dict[str, str]:
    """Lấy hàng loạt ảnh bìa từ MediaWiki prop=pageimages (50 tiêu đề / request), tự giải mã redirects/normalized."""
    found: dict[str, str] = {}
    for i in range(0, len(titles), chunk_size):
        chunk = titles[i : i + chunk_size]
        params = {
            "action": "query",
            "format": "json",
            "titles": "|".join(chunk),
            "prop": "pageimages",
            "piprop": "thumbnail",
            "pithumbsize": 1000,
            "pilimit": len(chunk),
            "redirects": 1,
        }
        try:
            res = requests.get(WIKI_API_URL, params=params, headers=HEADERS, timeout=20)
            if res.status_code != 200:
                continue
            q = res.json().get("query", {})
        except Exception:
            continue

        norm_map = {n["from"]: n["to"] for n in q.get("normalized", [])}
        redir_map = {r["from"]: r["to"] for r in q.get("redirects", [])}

        page_thumb_by_title: dict[str, str] = {}
        for pid, pinfo in q.get("pages", {}).items():
            if pid == "-1":
                continue
            thumb_src = (pinfo.get("thumbnail") or {}).get("source")
            if thumb_src and is_valid_image_url(thumb_src):
                page_thumb_by_title[pinfo.get("title", "")] = thumb_src

        for orig_title in chunk:
            cur = norm_map.get(orig_title, orig_title)
            visited = set()
            while cur in redir_map and cur not in visited:
                visited.add(cur)
                cur = redir_map[cur]
            if cur in page_thumb_by_title:
                found[orig_title] = page_thumb_by_title[cur]

        time.sleep(0.1)

    return found


def fetch_infobox_or_first_image(title: str) -> Optional[str]:
    """Fallback nhẹ cho các bài Wikipedia có ảnh trong Infobox/thumb nhưng không trả ở pageimages."""
    params = {
        "action": "parse",
        "format": "json",
        "page": title,
        "prop": "text",
        "redirects": 1,
    }
    try:
        res = requests.get(WIKI_API_URL, params=params, headers=HEADERS, timeout=15)
        if res.status_code != 200:
            return None
        html = res.json().get("parse", {}).get("text", {}).get("*", "")
        if not html:
            return None
        soup = BeautifulSoup(html, "html.parser")
        infobox = soup.find("table", class_=lambda c: c and "infobox" in c)
        if infobox:
            for img in infobox.find_all("img"):
                if is_valid_content_image(img) and img.get("src"):
                    return img["src"]
        for fig in soup.find_all(["figure", "div"], class_=lambda c: c and ("thumb" in c or "mw-halign" in c)):
            img = fig.find("img")
            if img and is_valid_content_image(img) and img.get("src"):
                return img["src"]
    except Exception:
        return None
    return None


def backfill_missing_images(
    db: Session,
    *,
    apply: bool = False,
    limit: Optional[int] = None,
    deep_infobox: bool = False,
) -> dict:
    """Tải bù ảnh bìa (is_thumbnail=True) cho các sự kiện chưa có bản ghi IMAGE nào trong bảng media."""
    has_img_sub = exists().where((Media.id_sukien == SuKien.id) & (Media.loai_media == "IMAGE"))
    q = (
        db.query(SuKien.id, SuKien.ten_sukien, SuKien.nam_dien_ra)
        .filter(~has_img_sub)
        .order_by(SuKien.id.asc())
    )
    if limit is not None and limit > 0:
        q = q.limit(limit)
    missing_events = q.all()

    titles = [ev.ten_sukien for ev in missing_events]
    pageimage_map = fetch_pageimages_batch(titles)

    candidates: list[tuple] = []
    no_wiki_image = 0
    for ev in missing_events:
        img_url = pageimage_map.get(ev.ten_sukien)
        if not img_url and deep_infobox:
            img_url = fetch_infobox_or_first_image(ev.ten_sukien)
            time.sleep(0.1)
        if img_url:
            candidates.append((ev, img_url))
        else:
            no_wiki_image += 1

    uploaded_count = 0
    download_failed = 0
    upload_failed = 0

    if apply:
        total_cand = len(candidates)
        for idx, (ev, img_url) in enumerate(candidates, 1):
            img_bytes = safe_download_image_bytes(img_url)
            if not img_bytes:
                download_failed += 1
                continue

            public_id = build_event_image_id(
                event_id=ev.id,
                event_title=f"{ev.ten_sukien}_img1",
                event_year=ev.nam_dien_ra,
            )
            cloud_url = upload_image_to_cloudinary_strict(img_bytes, public_id)
            if not cloud_url:
                upload_failed += 1
                continue

            db.add(
                Media(
                    id_sukien=ev.id,
                    loai_media="IMAGE",
                    url_link=cloud_url,
                    nguon_goc="Wikipedia",
                    tieu_de=ev.ten_sukien,
                    is_thumbnail=True,
                )
            )
            db.commit()
            uploaded_count += 1

            if idx % 20 == 0 or idx == total_cand:
                print(
                    f"  [BACKFILL] {idx}/{total_cand} | thành công: {uploaded_count} | lỗi tải: {download_failed} | lỗi cloud: {upload_failed}",
                    flush=True,
                )
            time.sleep(0.08)

    return {
        "missing_checked": len(missing_events),
        "wiki_candidates_found": len(candidates),
        "no_wiki_image": no_wiki_image,
        "uploaded": uploaded_count,
        "download_failed": download_failed,
        "upload_failed": upload_failed,
        "sample_candidates": [(ev.id, ev.ten_sukien, url[:70]) for ev, url in candidates[:15]],
    }


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="Sửa cờ is_thumbnail và tải bù ảnh đại diện cho sự kiện thiếu ảnh.")
    parser.add_argument("--apply", action="store_true", help="Ghi thật vào DB 1 và upload Cloudinary (mặc định là --dry-run).")
    parser.add_argument("--dry-run", action="store_true", help="Chỉ kiểm tra và in báo cáo (mặc định).")
    parser.add_argument("--repair-only", action="store_true", help="Chỉ sửa cờ is_thumbnail + xóa link 404, chưa tải ảnh mới.")
    parser.add_argument("--limit", type=int, default=None, help="Giới hạn số sự kiện thiếu ảnh cần xử lý.")
    parser.add_argument("--deep-infobox", action="store_true", help="Quét thêm HTML Infobox cho bài không có pageimages.")
    parser.add_argument("--skip-404-check", action="store_true", help="Bỏ qua kiểm tra HTTP HEAD 404 trên thumbnail đang hoạt động.")
    args = parser.parse_args()
    do_apply = bool(args.apply and not args.dry_run)

    mode = "APPLY" if do_apply else "DRY-RUN"
    print(f"[{mode}] Đang kết nối DB 1 kiểm tra bảng media...", flush=True)

    connect_args = {"connect_timeout": 15} if DATABASE_URL.startswith("postgresql") else {}
    cli_engine = create_engine(DATABASE_URL, pool_pre_ping=True, connect_args=connect_args)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cli_engine)
    db = SessionLocal()
    try:
        rep = repair_existing_thumbnails(db, check_404=not args.skip_404_check, apply=do_apply)
        print(
            f"[PHASE 1 - REPAIR] Sự kiện có ảnh: {rep['events_with_images']} | "
            f"Đã có thumb: {rep['already_has_thumbnail']} | "
            f"Xóa thumb 404: {rep['dead_404_deleted']} | "
            f"Bật is_thumbnail=True: {rep['thumbnails_promoted']}",
            flush=True,
        )

        if not args.repair_only:
            bf = backfill_missing_images(
                db,
                apply=do_apply,
                limit=args.limit,
                deep_infobox=args.deep_infobox,
            )
            print(
                f"[PHASE 2 - BACKFILL] Sự kiện chưa có ảnh: {bf['missing_checked']} | "
                f"Tìm thấy ảnh trên Wiki: {bf['wiki_candidates_found']} | "
                f"Wiki không có ảnh: {bf['no_wiki_image']} | "
                f"Đã upload Cloudinary: {bf['uploaded']} (lỗi tải: {bf['download_failed']}, lỗi cloud: {bf['upload_failed']})",
                flush=True,
            )
            if not do_apply:
                for eid, title, url in bf["sample_candidates"]:
                    print(f"  [CANDIDATE] #{eid} {title} -> {url}", flush=True)
    except Exception as exc:
        db.rollback()
        print(f"[LỖI] {exc}", file=sys.stderr, flush=True)
        raise
    finally:
        db.close()
        cli_engine.dispose()


if __name__ == "__main__":
    main()
