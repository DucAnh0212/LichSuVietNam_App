import calendar
import re
from typing import Optional, Tuple

from bs4 import BeautifulSoup

_BCE_MARKER = r"(?:tcn|trcn|trước\s+công\s+nguyên)"

# Mẫu 1: "ngày 7 tháng 5 năm 1954", "7 tháng 5, 1954", hoặc "7 tháng 5-1954"
_FULL_DMY_VN_RE = re.compile(
    rf"(?:ngày\s+)?(\d{{1,2}})\s+tháng\s+(\d{{1,2}})(?:\s*năm\s*(\d{{1,4}})|(?:\s*,\s*|\s*[-/]\s*|\s+)(\d{{3,4}}))\s*({_BCE_MARKER})?\b",
    flags=re.IGNORECASE,
)

# Mẫu 2: "30/4/1975" hoặc "07-05-1954" (năm bắt buộc 3-4 chữ số hoặc có hậu tố TCN)
_SLASH_DMY_RE = re.compile(
    rf"(?<!\d)(\d{{1,2}})\s*[/-]\s*(\d{{1,2}})\s*[/-]\s*(\d{{3,4}})\s*({_BCE_MARKER})?(?!\d)",
    flags=re.IGNORECASE,
)

# Mẫu 3: "tháng 11 năm 938", "tháng 3, 981", hoặc "tháng 3-1968"
_MY_VN_RE = re.compile(
    rf"tháng\s+(\d{{1,2}})(?:\s*năm\s*(\d{{1,4}})|(?:\s*,\s*|\s*[-/]\s*|\s+)(\d{{3,4}}))\s*({_BCE_MARKER})?\b",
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
    if not date_str or not date_str.strip():
        return (default_year, None, None)

    text = re.sub(r"\s+", " ", date_str.strip())

    # 1. Ưu tiên cao nhất: Ngày - Tháng - Năm đầy đủ (tiếng Việt hoặc dd/mm/yyyy)
    m = _FULL_DMY_VN_RE.search(text)
    if m:
        d, mo = int(m.group(1)), int(m.group(2))
        y_raw = int(m.group(3) or m.group(4))
        bce = bool(m.group(5))
        year = _valid_year(y_raw, bce)
        month, day = _valid_day_month(d, mo)
        if year is not None and month is not None:
            return (year, month, day)

    m = _SLASH_DMY_RE.search(text)
    if m:
        d, mo, y_raw, bce = int(m.group(1)), int(m.group(2)), int(m.group(3)), bool(m.group(4))
        year = _valid_year(y_raw, bce)
        month, day = _valid_day_month(d, mo)
        if year is not None and month is not None:
            return (year, month, day)

    # 2. Tháng - Năm (VD: "tháng 11 năm 938", "tháng 3-1968")
    m = _MY_VN_RE.search(text)
    if m:
        mo = int(m.group(1))
        y_raw = int(m.group(2) or m.group(3))
        bce = bool(m.group(4))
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


_ROMAN_CENTURIES = {
    "i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8,
    "ix": 9, "x": 10, "xi": 11, "xii": 12, "xiii": 13, "xiv": 14, "xv": 15,
    "xvi": 16, "xvii": 17, "xviii": 18, "xix": 19, "xx": 20, "xxi": 21,
}
_CENTURY_RE = re.compile(
    rf"(?:(đầu|giữa|cuối)\s+)?thế\s+k[ỷỉ](?:\s+thứ)?\s+(\d{{1,2}}|x{{0,2}}(?:ix|iv|v?i{{1,3}}|v))\s*({_BCE_MARKER})?\b",
    flags=re.IGNORECASE,
)


def parse_century_year(text: str) -> Optional[int]:
    """Ước lượng năm đại diện khi đoạn mô tả chỉ ghi thế kỷ (VD: 'đầu thế kỷ VII' -> 615, 'cuối thế kỷ 18' -> 1785)."""
    if not text:
        return None
    m = _CENTURY_RE.search(text)
    if not m:
        return None
    qualifier = (m.group(1) or "").strip().lower()
    raw_c = m.group(2).strip().lower()
    is_bce = bool(m.group(3))
    c_num = int(raw_c) if raw_c.isdigit() else _ROMAN_CENTURIES.get(raw_c)
    if not c_num or not (1 <= c_num <= 21):
        return None
    if is_bce:
        if qualifier == "đầu":
            return -(c_num * 100 - 15)
        if qualifier == "cuối":
            return -((c_num - 1) * 100 + 15)
        return -((c_num - 1) * 100 + 50)
    base = (c_num - 1) * 100
    if qualifier == "đầu":
        return base + 15
    if qualifier == "cuối":
        return base + 85
    return base + 50
