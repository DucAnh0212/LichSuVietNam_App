import calendar
import re
from typing import Optional, Tuple

from bs4 import BeautifulSoup

_BCE_MARKER = r"(?:tcn|trcn|trước\s+công\s+nguyên)"

# Mẫu 1: "ngày 7 tháng 5 năm 1954" hoặc "7 tháng 5, 1954"
_FULL_DMY_VN_RE = re.compile(
    rf"(?:ngày\s+)?(\d{{1,2}})\s+tháng\s+(\d{{1,2}})(?:\s*(?:năm|,)\s*|\s+)(\d{{1,4}})\s*({_BCE_MARKER})?\b",
    flags=re.IGNORECASE,
)

# Mẫu 2: "30/4/1975" hoặc "07-05-1954" (năm bắt buộc 3-4 chữ số hoặc có hậu tố TCN)
_SLASH_DMY_RE = re.compile(
    rf"(?<!\d)(\d{{1,2}})\s*[/-]\s*(\d{{1,2}})\s*[/-]\s*(\d{{3,4}})\s*({_BCE_MARKER})?(?!\d)",
    flags=re.IGNORECASE,
)

# Mẫu 3: "tháng 11 năm 938" hoặc "tháng 3, 981"
_MY_VN_RE = re.compile(
    rf"tháng\s+(\d{{1,2}})(?:\s*(?:năm|,)\s*|\s+)(\d{{1,4}})\s*({_BCE_MARKER})?\b",
    flags=re.IGNORECASE,
)

# Mẫu 4: "ngày 2 tháng 9" (chỉ có ngày + tháng, không có năm)
_DM_VN_RE = re.compile(
    r"(?:ngày\s+)?(\d{1,2})\s+tháng\s+(\d{1,2})(?!\d)",
    flags=re.IGNORECASE,
)

# Mẫu 5: "năm 938", "năm 2879 TCN", "257 TrCN"
_EXPLICIT_YEAR_RE = re.compile(
    rf"(?:năm\s+(\d{{1,4}})(?:\s*({_BCE_MARKER}))?|\b(\d{{1,4}})\s*({_BCE_MARKER}))\b",
    flags=re.IGNORECASE,
)

# Mẫu 6: Năm đứng độc lập (chỉ dùng cho chuỗi ngày ngắn như Infobox <= 120 ký tự)
_BARE_YEAR_RE = re.compile(
    rf"(?<!\d)(\d{{3,4}})\s*({_BCE_MARKER})?(?!\d)",
    flags=re.IGNORECASE,
)


def clean_wiki_text(raw_text: str) -> str:
    """
    Làm sạch văn bản lấy từ Wikipedia:
    1. Xóa các thẻ chú thích dạng [1], [2], [a], [cần dẫn nguồn], [sửa | sửa mã nguồn]...
    2. Xóa khoảng trắng thừa, dòng trống liên tiếp.
    """
    if not raw_text:
        return ""

    # Nếu có dính thẻ HTML thì lọc lấy text thuần trước
    soup = BeautifulSoup(raw_text, "html.parser")
    # Xóa các thẻ rác của Wiki như bảng chú thích (sup.reference), nút sửa (span.mw-editsection)
    for tag in soup.find_all(["sup", "span"], class_=["reference", "mw-editsection"]):
        tag.decompose()
    soup.smooth()

    text = soup.get_text(separator="\n")

    # Dùng Regex quét sạch các dấu ngoặc vuông chú thích còn sót lại: [1], [12], [cần dẫn nguồn]...
    text = re.sub(r"\[(\d+|[a-zA-Z]|cần dẫn nguồn|sửa.*?|chú thích.*?)\]", "", text, flags=re.IGNORECASE)

    # Dọn dẹp khoảng trắng thừa và khoảng trắng lạc trước dấu câu
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"[ \t]+([.,;:!?])", r"\1", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)

    return text.strip()


def _valid_year(val: int, is_bce: bool) -> Optional[int]:
    signed = -val if is_bce else val
    if -3000 <= signed <= 2100 and signed != 0:
        return signed
    return None


def _valid_day_month(day: Optional[int], month: Optional[int]) -> Tuple[Optional[int], Optional[int]]:
    if month is not None and not (1 <= month <= 12):
        month = None
    if day is not None:
        max_day = calendar.monthrange(2024, month)[1] if month is not None else 31
        if not (1 <= day <= max_day):
            day = None
    return month, day


def parse_historical_date(
    date_str: str,
    default_year: Optional[int] = None,
) -> Tuple[Optional[int], Optional[int], Optional[int]]:
    """
    Phân tích chuỗi thời gian của Wiki thành bộ 3 số nguyên: (nam, thang, ngay).
    Hỗ trợ năm Trước Công Nguyên (TCN / TrCN -> Số âm) mà không nhầm số quân/số cuối đoạn văn.
    """
    if not date_str or not date_str.strip():
        return (default_year, None, None)

    text = re.sub(r"\s+", " ", date_str.strip())

    # 1. Ưu tiên cao nhất: Ngày - Tháng - Năm đầy đủ (tiếng Việt hoặc dd/mm/yyyy)
    for pattern in (_FULL_DMY_VN_RE, _SLASH_DMY_RE):
        m = pattern.search(text)
        if m:
            d, mo, y_raw, bce = int(m.group(1)), int(m.group(2)), int(m.group(3)), bool(m.group(4))
            year = _valid_year(y_raw, bce)
            month, day = _valid_day_month(d, mo)
            if year is not None and month is not None:
                return (year, month, day)

    # 2. Tháng - Năm (VD: "tháng 11 năm 938")
    m = _MY_VN_RE.search(text)
    if m:
        mo, y_raw, bce = int(m.group(1)), int(m.group(2)), bool(m.group(3))
        year = _valid_year(y_raw, bce)
        month, _ = _valid_day_month(None, mo)
        if year is not None and month is not None:
            return (year, month, None)

    # 3. Tách riêng năm tường minh ("năm 938", "2879 TCN") và ngày/tháng nếu có
    year = default_year
    m_year = _EXPLICIT_YEAR_RE.search(text)
    if m_year:
        y_raw = int(m_year.group(1) or m_year.group(3))
        bce = bool(m_year.group(2) or m_year.group(4))
        parsed_y = _valid_year(y_raw, bce)
        if parsed_y is not None:
            year = parsed_y
    elif len(text) <= 120:
        # Chỉ nhận số năm đứng trần trong chuỗi ngày ngắn (như ô Infobox), không quét đoạn văn dài
        for m_bare in _BARE_YEAR_RE.finditer(text):
            parsed_y = _valid_year(int(m_bare.group(1)), bool(m_bare.group(2)))
            if parsed_y is not None:
                year = parsed_y
                break

    month, day = None, None
    m_dm = _DM_VN_RE.search(text)
    if m_dm:
        month, day = _valid_day_month(int(m_dm.group(1)), int(m_dm.group(2)))
    else:
        m_only_month = re.search(r"tháng\s+(\d{1,2})(?!\d)", text, flags=re.IGNORECASE)
        if m_only_month:
            month, _ = _valid_day_month(None, int(m_only_month.group(1)))

    return (year, month, day)


def split_summary_and_detail(full_clean_text: str, max_summary_chars: int = 350) -> Tuple[str, str]:
    """
    Tách văn bản thành 2 phần:
    - noi_dung_tom_tat: Đoạn văn đầu tiên (giới hạn ký tự để hiển thị đẹp trên thẻ Card Timeline của Tín).
    - noi_dung_chi_tiet: Toàn bộ bài viết đầy đủ.
    """
    if not full_clean_text:
        return ("", "")

    paragraphs = [p.strip() for p in full_clean_text.split("\n\n") if len(p.strip()) > 30]
    if not paragraphs:
        return (full_clean_text[:max_summary_chars], full_clean_text)

    first_para = paragraphs[0]
    if len(first_para) > max_summary_chars:
        summary = first_para[:max_summary_chars].rsplit(" ", 1)[0] + "..."
    else:
        summary = first_para

    return (summary, full_clean_text)
