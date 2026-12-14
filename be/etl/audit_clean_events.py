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
import re
import sys
from datetime import datetime, timezone
from typing import Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from sqlalchemy import create_engine, func, tuple_
from sqlalchemy.orm import Session, sessionmaker

from database_config import DATABASE_URL, GiaiDoanLichSu, LienKetSuKien, Media, SuKien, TienTrinhDoc
from deps import is_valid_causal_link
from etl.crawl_wiki import (
    extract_title_year_constraint,
    find_era_id,
    is_offtopic_contemporary_title,
)
from etl.data_cleaner import parse_century_year, parse_historical_date

_INLINE_IMAGE_RE = re.compile(r"\[\[IMAGE:[^\]]*\]\]")
_YEAR_RANGE_IN_TEXT_RE = re.compile(
    r"(?:giai\s+đoạn|từ\s+năm|từ|trong\s+khoảng|\()\s*(\d{3,4})\s*(?:đến|tới|[-–—])\s*(\d{3,4})\b",
    re.IGNORECASE,
)
_LIFESPAN_RE = re.compile(
    r"\([^)]*?(?:(\d{3,4})|\?)\s*[-–—]\s*(\d{3,4})\s*\??\s*\)",
    re.IGNORECASE,
)
_ANY_EVENT_YEAR_RE = re.compile(
    r"(?:năm|vào|ngày\s+\d{1,2}\s+tháng\s+\d{1,2}(?:\s+năm|,)?\s*)\s*(1\d{3}|20[0-2]\d)\b",
    re.IGNORECASE,
)

# Danh sách chuẩn hóa đích danh (khóa viết thường) cho các sự kiện/nhân vật lịch sử bị parser cũ bắt sai năm
CURATED_EVENT_DATE_FIXES: dict[str, tuple[int, Optional[int], Optional[int]]] = {
    # Cổ đại & Bắc thuộc
    "thời kỳ bắc thuộc lần thứ nhất": (-207, None, None),
    "đồ thư": (-214, None, None),
    "tây vu vương": (-111, None, None),
    "thi sách": (40, 1, 15),
    "thánh thiên": (40, None, None),
    "tam trinh": (40, None, None),
    "lê thị hoa": (40, None, None),
    "hồ đề": (40, None, None),
    "thời kỳ bắc thuộc lần thứ hai": (43, None, None),
    "khởi nghĩa chu đạt": (157, None, None),
    "chu đạt": (157, None, None),
    "chiến dịch giao quảng": (263, None, None),
    "lý trường nhân": (468, None, None),
    "lý thúc hiến": (485, None, None),
    "thời kỳ bắc thuộc lần thứ ba": (602, None, None),
    "chiến tranh tùy–vạn xuân": (602, None, None),
    "các cuộc khởi nghĩa thời bắc thuộc lần 3": (602, None, None),
    "khởi nghĩa lê ngọc": (618, None, None),
    "lý tự tiên": (687, 7, None),
    "mai hắc đế": (713, None, None),
    "mai thúc huy": (722, None, None),
    "phùng hưng": (766, None, None),
    "phùng an": (791, None, None),
    "dương chí liệt": (819, None, None),
    "khởi nghĩa dương thanh": (819, None, None),
    # Phong kiến độc lập
    "loạn hai thôn đường, nguyễn": (965, None, None),
    "12 sứ quân": (966, None, None),
    "lịch sử chiến tranh việt – chiêm": (982, None, None),
    "lịch sử chiến tranh trung quốc – việt nam": (938, None, None),
    "toa đô": (1285, None, None),
    "trần nguyệt hồ": (1407, None, None),
    "nguyễn chích": (1424, None, None),
    "xung đột công ty đông ấn hà lan với đàng trong": (1643, None, None),
    "cố đô huế": (1687, None, None),
    "lê duy mật": (1738, None, None),
    "quần thể di tích tây sơn thượng đạo": (1771, None, None),
    "trương văn hiến": (1771, None, None),
    "hồ văn tự": (1771, None, None),
    "đào văn hổ": (1771, None, None),
    "đống công trường": (1771, None, None),
    "đặng văn chân": (1771, None, None),
    "đặng văn long": (1771, None, None),
    "nguyễn văn điểm": (1771, None, None),
    "nguyễn văn danh (tướng nhà tây sơn)": (1771, None, None),
    "ngô thế lân": (1775, None, None),
    "quan hệ giữa nguyễn ánh và người pháp": (1777, None, None),
    "trịnh thất": (1785, None, None),
    "trần thiên bảo": (1785, None, None),
    "ô thạch nhị": (1785, None, None),
    "cờ tây sơn": (1788, None, None),
    "thiên hạ đại tín bài": (1788, None, None),
    "đô đốc bảo": (1789, 1, None),
    "sầm nghi đống": (1789, 1, 30),
    "thượng duy thăng": (1789, 1, None),
    "lê ngọc hân": (1789, None, None),
    "võ đình tú": (1789, None, None),
    "nguyễn thiếp": (1788, None, None),
    "ninh tốn": (1788, None, None),
    "trần quang diệu": (1789, None, None),
    "nguyễn văn bảo": (1798, None, None),
    "nguyễn văn xuân (tướng nhà nguyễn)": (1802, None, None),
    "cuộc nổi dậy ở đá vách": (1803, None, None),
    "lê duy lương": (1833, None, None),
    "cuộc nổi dậy nông văn vân": (1833, 7, None),
    # Cận đại & Pháp thuộc
    "chiến dịch nam kỳ": (1858, 9, 1),
    "campuchia thuộc pháp": (1863, 8, 11),
    "pu kom pô": (1865, None, None),
    "phan ngọc tòng": (1868, None, None),
    "nguyễn phạm tuân": (1873, None, None),
    "ngô lợi": (1867, None, None),
    "henri rivière": (1883, 5, 19),
    "tôn thất thuyết": (1885, 7, 5),
    "khởi nghĩa hương khê": (1885, None, None),
    "hà văn mỹ": (1885, None, None),
    "đinh gia quế": (1885, None, None),
    "đốc tít": (1885, None, None),
    "phạm thận duật": (1885, None, None),
    "đinh văn chất": (1885, None, None),
    "lê trung đình": (1885, None, None),
    "trương đình hội": (1885, None, None),
    "phạm huy quang": (1885, None, None),
    "nguyễn đôn tiết": (1886, None, None),
    "vương thúc mậu": (1885, None, None),
    "nguyễn hữu đồng": (1885, None, None),
    "đèo văn trị": (1885, None, None),
    "nguyễn tấn kỳ": (1885, None, None),
    "nguyễn tự tân": (1885, None, None),
    "nguyễn bá loan": (1885, None, None),
    "nguyễn văn giáp": (1885, None, None),
    "nguyễn chanh": (1885, None, None),
    "đốc ngữ": (1888, None, None),
    "võ trọng bình": (1873, None, None),
    "nguyễn mậu kiến": (1873, None, None),
    "trần thiện chánh": (1861, None, None),
    "phan cư chánh": (1874, None, None),
    "nguyễn ngọc tương (quan nhà nguyễn)": (1885, None, None),
    "vũ công tự": (1885, None, None),
    "nguyễn tiểu la": (1904, None, None),
    "nguyễn thức đường": (1908, None, None),
    "phong trào hội kín nam kỳ": (1913, None, None),
    "việt nam trong chiến tranh thế giới thứ nhất": (1914, None, None),
    "phá ngục lao bảo": (1915, 9, 28),
    "phú riềng đỏ": (1930, 2, 3),
    "vũ hồng khanh": (1930, 2, 10),
    "việt nam trong chiến tranh thế giới thứ hai": (1939, 9, None),
    "chiến tranh pháp – thái": (1940, 10, None),
    "mặt trận đông nam á trong chiến tranh thế giới thứ hai": (1941, 12, 8),
    # Kháng chiến chống Pháp
    "bộ đội bình xuyên": (1945, 9, None),
    "chiến tranh đông dương": (1946, 12, 19),
    "khu tự trị nùng": (1947, None, None),
    "thảm sát tại cầu ác": (1948, None, None),
    "chiến tranh nhân dân": (1946, None, None),
    "vây lấn": (1954, 3, None),
    "lấn dũi": (1954, 3, None),
    "street without joy": (1953, 7, None),
    "chiến cục đông xuân 1953–1954": (1953, 10, None),
    "cải cách ruộng đất tại miền bắc việt nam": (1953, 12, 4),
    "vĩ tuyến 17 bắc": (1954, 7, 21),
    # Kháng chiến chống Mỹ
    "hoạt động của cia tại việt nam": (1954, None, None),
    "đệ nhất cộng hòa (việt nam cộng hòa)": (1955, 10, 26),
    "chiến tranh việt nam": (1955, 11, 1),
    "can thiệp của hoa kỳ trong chiến tranh việt nam": (1955, None, None),
    "nổi dậy quỳnh lưu, nghệ an": (1956, 11, 2),
    "thảm sát châu đốc": (1957, 7, 11),
    "địa phương quân và nghĩa quân": (1955, None, None),
    "trung hoa dân quốc trong chiến tranh việt nam": (1955, None, None),
    "viện trợ nước ngoài trong chiến tranh việt nam": (1955, None, None),
    "biệt động sài gòn": (1960, None, None),
    "chiến tranh việt nam (miền nam, 1960–1965)": (1960, None, None),
    "chất độc da cam": (1961, 8, 10),
    "chiến dịch ranch hand": (1961, 8, 10),
    "hậu quả chất độc da cam tại việt nam": (1961, None, None),
    "bộ chỉ huy viện trợ quân sự mỹ tại việt nam": (1962, 2, 8),
    "long cheng": (1962, None, None),
    "macvsog": (1964, 1, 24),
    "đột kích tàu usns card": (1964, 5, 2),
    "nhiều lá cờ": (1964, 4, 23),
    "chiến tranh phá hoại": (1964, 8, 5),
    "chiến tranh cục bộ (chiến tranh việt nam)": (1965, 3, 8),
    "đoàn cố vấn quân sự liên xô tại việt nam": (1965, 7, None),
    "sự kiện cẩm nê": (1965, 8, 3),
    "bộ chỉ huy quân sự hàn quốc tại việt nam": (1965, 9, 25),
    "nắm thắt lưng địch mà đánh": (1965, None, None),
    "chiến dịch hiệp đức – đồng dương": (1965, 11, 17),
    "mật khu long nguyên": (1965, None, None),
    "mật khu mây tào": (1965, None, None),
    "các địa bàn quân sự của quân giải phóng miền nam việt nam": (1961, None, None),
    "thảm sát bình an": (1966, 2, 26),
    "chiến dịch marigold": (1966, 6, None),
    "quảng trường leatherneck": (1966, None, None),
    "pardo's push": (1967, 3, 10),
    "thảm sát đắk sơn": (1967, 12, 5),
    "thảm sát huế tết mậu thân": (1968, 1, 31),
    "fracture jaw": (1968, 2, None),
    "trận bạch đằng trên sông hiếu": (1968, 2, None),
    "nhân dân tự vệ": (1968, 6, 19),
    "chiến dịch lam sơn 719": (1971, 1, 30),
    "đại lộ kinh hoàng": (1972, 4, 29),
    "chiến dịch enhance và enhance plus": (1972, 5, 17),
    "hang tám cô": (1972, 11, 14),
    "trại davis": (1973, 1, 28),
    "chiến dịch hòn la": (1972, 5, 29),
    "tổn thất nhân mạng trong chiến tranh việt nam": (1975, 4, 30),
    "chiến dịch cuộc sống mới": (1975, 4, None),
    "thuyền nhân": (1975, 4, 30),
    # Thống nhất, Biên giới & Hiện đại
    "nhà diện 2/iv": (1975, 5, None),
    "chiến tranh biên giới việt nam – campuchia": (1977, 4, 30),
    "lê đình chinh": (1978, 8, 25),
    "trận lào cai": (1979, 2, 17),
    "hứa thế hữu": (1979, 2, 17),
    "dương đắc chí": (1979, 2, 17),
    "đài tưởng niệm chiến tranh việt nam": (1982, 11, 13),
    "hội nạn nhân chất độc da cam/đioxin việt nam": (2004, 1, 10),
    "vụ kiện hậu quả chất độc màu da cam trong chiến tranh việt nam": (2004, 1, 30),
    "vụ hạ giàn khoan hải dương 981": (2014, 5, 2),
    "ngày cựu chiến binh chiến tranh việt nam quốc gia": (2017, 3, 29),
}

# Các bài hoàn toàn ngoại lai (lịch sử nước khác, phim, thiên tai/tai nạn hiện đại, khái niệm chung, cơ quan hành chính)
OFFTOPIC_NON_VN_TITLES: set[str] = {
    "đạo luật s-219 (canada)",
    "trận vũ hán",
    "số người thiệt mạng trong thảm sát nam kinh",
    "mông cổ xâm lược java",
    "sự kiện phá đê hoa viên khẩu",
    "trận nam xương",
    "binh đoàn viễn chinh thượng hải",
    "tùng giang (tỉnh)",
    "thập toàn võ công",
    "biệt đội hải cẩu campuchia",
    "lực lượng đặc biệt khmer",
    "tiểu đoàn biệt kích dù campuchia",
    "lục quân quốc gia khmer",
    "lục quân nội mông",
    "chính phủ tự trị chống cộng đông hà bắc",
    "cục quản lý đê điều và phòng, chống thiên tai",
    "cải tạo lao động",
    "lấy chiến tranh nuôi chiến tranh",
    "phản bội (phim)",
    "bão sơn tinh (2018)",
    "vụ nổ tại hà đông 2016",
    "chìm tàu dìn ký (2011)",
    "các trận lũ lớn ở miền bắc việt nam",
    "cống hiệp hòa",
    "gián khẩu",
    "nakajima kesago",
    "john rabe",
    "matsui iwane",
    "đội tuyển bóng đá quốc gia mãn châu quốc",
    "phương diện quân trung tâm trung quốc",
    "đại dịch cúm 2009 tại việt nam",
}


def normalize_link_direction(src_year: int, dst_year: int) -> str:
    """Chuẩn hóa loại liên kết nhân-quả tất định theo thứ tự mốc năm."""
    if dst_year < src_year:
        return "TIEN_DE"
    if dst_year > src_year:
        return "KET_QUA"
    return "DONG_THOI"


def _strip_inline_images(text: Optional[str]) -> str:
    if not text:
        return ""
    return _INLINE_IMAGE_RE.sub(" ", text)


def _extract_year_from_snippets(
    summary: Optional[str],
    detail_head: Optional[str],
) -> tuple[Optional[int], Optional[int], Optional[int], Optional[str]]:
    """Thử khôi phục mốc năm hợp lệ (>= 40 hoặc <= -100) từ tóm tắt và đoạn đầu bài chi tiết."""
    sources = [
        ("summary", _strip_inline_images(summary)[:400]),
        ("detail", _strip_inline_images(detail_head)[:1500]),
    ]

    for label, snippet in sources:
        if not snippet or not snippet.strip():
            continue

        y, m, d = parse_historical_date(snippet)
        if y is not None and (y >= 40 or y <= -100):
            return y, m, d, f"{label}_date"

        m_range = _YEAR_RANGE_IN_TEXT_RE.search(snippet)
        if m_range:
            y1, y2 = int(m_range.group(1)), int(m_range.group(2))
            if 40 <= y1 <= 2020 and 40 <= y2 <= 2020 and y1 <= y2:
                return y1, None, None, f"{label}_range({y1}-{y2})"

        m_any = _ANY_EVENT_YEAR_RE.search(snippet)
        if m_any:
            y_any = int(m_any.group(1))
            if 1000 <= y_any <= 2020:
                return y_any, None, None, f"{label}_explicit_year"

        m_life = _LIFESPAN_RE.search(snippet[:220])
        if m_life:
            y_birth = int(m_life.group(1)) if m_life.group(1) else None
            y_death = int(m_life.group(2))
            if 40 <= y_death <= 2020:
                active_y = min(y_death, y_birth + 25) if (y_birth and 40 <= y_birth < y_death) else y_death
                return active_y, None, None, f"{label}_lifespan"

        c_y = parse_century_year(snippet[:400])
        if c_y is not None and (c_y >= 40 or c_y <= -100):
            return c_y, None, None, f"{label}_century"

    return None, None, None, None


def detect_event_date_fix(
    title: str,
    current_year: int,
    current_month: Optional[int],
    current_day: Optional[int],
    summary: Optional[str] = None,
    detail_head: Optional[str] = None,
) -> Optional[dict]:
    """Phát hiện bản ghi su_kien bị lệch năm (bao gồm năm 0..39, 40..900, năm âm và năm >900 mâu thuẫn)."""
    clean_title = (title or "").strip()
    lowered = clean_title.lower()

    # 1. Ưu tiên danh sách chuẩn hóa đích danh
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

    # 2. Đối chiếu năm rõ ràng trong tiêu đề: (YYYY), (..., YYYY–YYYY), hoặc năm/khoảng năm cuối tiêu đề
    min_y, max_y = extract_title_year_constraint(clean_title)
    if min_y is not None and max_y is not None:
        if not (min_y <= current_year <= max_y):
            target_year = min_y
            new_m, new_d = None, None
            for snippet in (_strip_inline_images(summary)[:350], _strip_inline_images(detail_head)[:600]):
                if not snippet:
                    continue
                s_y, s_m, s_d = parse_historical_date(snippet, default_year=target_year)
                if s_y == target_year and s_m is not None:
                    new_m, new_d = s_m, s_d
                    break
            return {
                "reason": f"title_year_mismatch({min_y}..{max_y})",
                "new_year": target_year,
                "new_month": new_m,
                "new_day": new_d,
            }
        return None

    # 3. Khôi phục năm cho toàn bộ bản ghi đang nằm ở 0..900 (gồm cả năm 0 và 1..39!)
    if 0 <= current_year <= 900:
        rec_y, rec_m, rec_d, src_tag = _extract_year_from_snippets(summary, detail_head)
        if rec_y is not None and rec_y != current_year:
            # Với năm 0..39: luôn thay thế; với 40..900: chỉ thay khi khôi phục ra năm >= 1000 hoặc cách xa rõ rệt
            if current_year <= 39 or rec_y >= 1000:
                return {
                    "reason": f"{src_tag}_recovery({current_year}->{rec_y})",
                    "new_year": rec_y,
                    "new_month": rec_m,
                    "new_day": rec_d,
                }

    # 4. Bắt lỗi bài > 900 bị gắn nhầm năm tài liệu tham khảo (VD 2007..2020) dù tiểu sử kết thúc trước đó rất lâu
    if current_year > 900 and summary:
        m_life = _LIFESPAN_RE.search(_strip_inline_images(summary)[:220])
        if m_life:
            y_birth = int(m_life.group(1)) if m_life.group(1) else None
            y_death = int(m_life.group(2))
            if 40 <= y_death <= 2020 and (
                current_year > y_death + 5 or (y_birth and current_year < y_birth - 5)
            ):
                active_y = min(y_death, y_birth + 25) if (y_birth and 40 <= y_birth < y_death) else y_death
                return {
                    "reason": f"lifespan_contradiction({current_year}->{active_y})",
                    "new_year": active_y,
                    "new_month": None,
                    "new_day": None,
                }

    return None


def detect_offtopic_event(title: str, effective_year: Optional[int]) -> Optional[str]:
    """Nhận diện bài thời sự đương đại lạc tông hoặc bài ngoại lai không thuộc lịch sử Việt Nam."""
    lowered = (title or "").strip().lower()
    if lowered in OFFTOPIC_NON_VN_TITLES:
        return "offtopic_non_vn"
    return is_offtopic_contemporary_title(title, effective_year)


def audit_and_clean_db(
    db: Session,
    apply: bool = False,
    backup_path: Optional[str] = None,
) -> dict:
    """Rà soát (và tùy chọn áp dụng) sửa năm lệch, xóa bài lạc tông, cập nhật giai đoạn, lọc nhiễu & chuẩn hóa liên kết."""
    eras = (
        db.query(GiaiDoanLichSu)
        .order_by(GiaiDoanLichSu.nam_bat_dau.asc(), GiaiDoanLichSu.id.asc())
        .all()
    )
    # Chỉ đọc 7 cột gọn nhẹ + 1500 ký tự đầu của noi_dung_chi_tiet (tương thích cả PostgreSQL & SQLite)
    events = (
        db.query(
            SuKien.id,
            SuKien.id_giai_doan,
            SuKien.ten_sukien,
            SuKien.nam_dien_ra,
            SuKien.thang_dien_ra,
            SuKien.ngay_dien_ra,
            SuKien.noi_dung_tom_tat,
            func.substr(SuKien.noi_dung_chi_tiet, 1, 1500).label("detail_head"),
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
    effective_eras: dict[int, Optional[int]] = {}
    remaining_year_0_39: list[dict] = []

    for ev in events:
        fix = detect_event_date_fix(
            title=ev.ten_sukien,
            current_year=ev.nam_dien_ra,
            current_month=ev.thang_dien_ra,
            current_day=ev.ngay_dien_ra,
            summary=ev.noi_dung_tom_tat,
            detail_head=ev.detail_head,
        )
        eff_y = fix["new_year"] if fix else ev.nam_dien_ra
        eff_m = fix["new_month"] if fix else ev.thang_dien_ra
        eff_d = fix["new_day"] if fix else ev.ngay_dien_ra

        offtopic_reason = detect_offtopic_event(ev.ten_sukien, eff_y)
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
        if 0 <= eff_y <= 39:
            remaining_year_0_39.append({"id": ev.id, "nam_dien_ra": eff_y, "ten_sukien": ev.ten_sukien})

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

        eff_era_id = ev.id_giai_doan
        if eras:
            expected_era_id = find_era_id(eff_y, eras, month=eff_m, day=eff_d)
            if expected_era_id is not None:
                eff_era_id = expected_era_id
                if ev.id_giai_doan != expected_era_id:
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
        effective_eras[ev.id] = eff_era_id

        if len(row_patch) > 1:
            event_updates.append(row_patch)

    # Đọc lien_ket_su_kien dạng tuple nhẹ: lọc bỏ cạnh Navbox cách quá xa năm & chuẩn hóa chiều các cạnh hợp lệ
    links = db.query(
        LienKetSuKien.id_sukien_goc,
        LienKetSuKien.id_sukien_lien_quan,
        LienKetSuKien.loai_lien_ket,
    ).all()
    link_fixes: list[dict] = []
    link_prunes: list[tuple[int, int]] = []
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
        if not is_valid_causal_link(src_y, dst_y, effective_eras.get(src_id), effective_eras.get(dst_id)):
            link_prunes.append((src_id, dst_id))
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
        "link_prunes_count": len(link_prunes),
        "link_fixes_count": len(link_fixes),
        "remaining_year_0_39_count": len(remaining_year_0_39),
        "remaining_year_0_39": remaining_year_0_39,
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

        pair_key = tuple_(LienKetSuKien.id_sukien_goc, LienKetSuKien.id_sukien_lien_quan)

        if link_prunes:
            for i in range(0, len(link_prunes), 500):
                batch = link_prunes[i : i + 500]
                db.query(LienKetSuKien).filter(pair_key.in_(batch)).delete(synchronize_session=False)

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
            f"Xóa lạc tông/ngoại lai: {report['offtopic_deletes_count']} | "
            f"Cắt liên kết nhiễu (lệch thời đại): {report['link_prunes_count']} | "
            f"Chuẩn hóa chiều liên kết: {report['link_fixes_count']} | "
            f"Còn sót năm 0..39: {report['remaining_year_0_39_count']}",
            flush=True,
        )
        cap = None if args.show_all else 50
        for item in report["date_fixes"][:cap]:
            print(
                f"  [DATE] #{item['id']} {item['ten_sukien']}: "
                f"{item['old']['nam_dien_ra']} -> {item['new']['nam_dien_ra']} ({item['reason']})",
                flush=True,
            )
        for item in report["offtopic_deletes"][:cap]:
            print(f"  [DELETE] #{item['id']} ({item['nam_dien_ra']}) {item['ten_sukien']} [{item['reason']}]", flush=True)
        for item in report["remaining_year_0_39"][:cap]:
            print(f"  [REMAIN 0..39] #{item['id']} ({item['nam_dien_ra']}) {item['ten_sukien']}", flush=True)
        if not args.show_all and (
            len(report["date_fixes"]) > 50 or len(report["offtopic_deletes"]) > 50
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
