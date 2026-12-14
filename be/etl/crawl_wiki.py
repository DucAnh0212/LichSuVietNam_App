import logging
import os
import re
import sys
import time
from typing import Optional

import cloudinary
import cloudinary.uploader
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

logging.basicConfig(level=logging.WARNING)
logging.getLogger("sqlalchemy.engine").setLevel(logging.ERROR)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)
load_dotenv(dotenv_path=os.path.join(BASE_DIR, ".env"))

cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
    secure=True,
)

from sqlalchemy.orm import sessionmaker
from database_config import GiaiDoanLichSu, LienKetSuKien, Media, SuKien, engine
from deps import MAX_CAUSAL_LINK_YEAR_GAP, MAX_SAME_ERA_LINK_YEAR_GAP, is_valid_causal_link
from etl.cloud_helper import build_event_image_id
from etl.data_cleaner import clean_wiki_text, parse_historical_date, split_summary_and_detail

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)

WIKI_API_URL = "https://vi.wikipedia.org/w/api.php"
HEADERS = {
    "User-Agent": "VietnamHistoryInteractiveApp/3.0 (https://github.com/lichsuvn; contact@lichsuvn.edu.vn) Python-Requests"
}

CORE_SEED_EVENTS = [
    {"wiki_title": "Khởi nghĩa Hai Bà Trưng", "nam": 40, "thang": 3, "ngay": None},
    {"wiki_title": "Khởi nghĩa Bà Triệu", "nam": 248, "thang": None, "ngay": None},
    {"wiki_title": "Khởi nghĩa Lý Bí", "nam": 542, "thang": None, "ngay": None},
    {"wiki_title": "Khởi nghĩa Mai Thúc Loan", "nam": 713, "thang": None, "ngay": None},
    {"wiki_title": "Khởi nghĩa Phùng Hưng", "nam": 766, "thang": None, "ngay": None},
    {"wiki_title": "Trận Bạch Đằng (938)", "nam": 938, "thang": 11, "ngay": None},
    {"wiki_title": "Loạn 12 sứ quân", "nam": 966, "thang": None, "ngay": None},
    {"wiki_title": "Chiến tranh Tống–Việt (981)", "nam": 981, "thang": 3, "ngay": None},
    {"wiki_title": "Chiếu dời đô", "nam": 1010, "thang": 7, "ngay": None},
    {"wiki_title": "Chiến tranh Tống–Việt (1075–1077)", "nam": 1077, "thang": 3, "ngay": None},
    {"wiki_title": "Hội nghị Bình Than", "nam": 1282, "thang": 10, "ngay": None},
    {"wiki_title": "Hội nghị Diên Hồng", "nam": 1284, "thang": 12, "ngay": None},
    {"wiki_title": "Trận Chương Dương", "nam": 1285, "thang": 6, "ngay": None},
    {"wiki_title": "Trận Bạch Đằng (1288)", "nam": 1288, "thang": 4, "ngay": 9},
    {"wiki_title": "Chiến tranh Việt–Chiêm (1367–1396)", "nam": 1367, "thang": None, "ngay": None},
    {"wiki_title": "Chiến tranh Minh–Đại Ngu", "nam": 1406, "thang": 11, "ngay": None},
    {"wiki_title": "Khởi nghĩa Lam Sơn", "nam": 1418, "thang": 2, "ngay": 7},
    {"wiki_title": "Trận Tốt Động – Chúc Động", "nam": 1426, "thang": 11, "ngay": None},
    {"wiki_title": "Trận Chi Lăng – Xương Giang", "nam": 1427, "thang": 10, "ngay": None},
    {"wiki_title": "Hội thề Đông Quan", "nam": 1427, "thang": 12, "ngay": 10},
    {"wiki_title": "Chiến tranh Lê–Mạc", "nam": 1533, "thang": None, "ngay": None},
    {"wiki_title": "Trịnh–Nguyễn phân tranh", "nam": 1627, "thang": None, "ngay": None},
    {"wiki_title": "Phong trào Tây Sơn", "nam": 1771, "thang": None, "ngay": None},
    {"wiki_title": "Trận Rạch Gầm – Xoài Mút", "nam": 1785, "thang": 1, "ngay": 19},
    {"wiki_title": "Trận Ngọc Hồi – Đống Đa", "nam": 1789, "thang": 1, "ngay": 30},
    {"wiki_title": "Chiến dịch Đà Nẵng (1858–1860)", "nam": 1858, "thang": 9, "ngay": 1},
    {"wiki_title": "Phong trào Cần Vương", "nam": 1885, "thang": 7, "ngay": 13},
    {"wiki_title": "Khởi nghĩa Yên Thế", "nam": 1884, "thang": 3, "ngay": 16},
    {"wiki_title": "Phong trào Đông Du", "nam": 1905, "thang": None, "ngay": None},
    {"wiki_title": "Khởi nghĩa Yên Bái", "nam": 1930, "thang": 2, "ngay": 10},
    {"wiki_title": "Xô viết Nghệ Tĩnh", "nam": 1930, "thang": 9, "ngay": 12},
    {"wiki_title": "Cách mạng Tháng Tám", "nam": 1945, "thang": 8, "ngay": 19},
    {"wiki_title": "Tuyên ngôn độc lập (Việt Nam Dân chủ Cộng hòa)", "nam": 1945, "thang": 9, "ngay": 2},
    {"wiki_title": "Toàn quốc kháng chiến", "nam": 1946, "thang": 12, "ngay": 19},
    {"wiki_title": "Chiến dịch Việt Bắc Thu - Đông 1947", "nam": 1947, "thang": 10, "ngay": 7},
    {"wiki_title": "Chiến dịch Biên giới", "nam": 1950, "thang": 9, "ngay": 16},
    {"wiki_title": "Chiến dịch Hòa Bình", "nam": 1951, "thang": 11, "ngay": 14},
    {"wiki_title": "Chiến dịch Tây Bắc", "nam": 1952, "thang": 10, "ngay": 14},
    {"wiki_title": "Chiến dịch Điện Biên Phủ", "nam": 1954, "thang": 5, "ngay": 7},
    {"wiki_title": "Hiệp định Genève, 1954", "nam": 1954, "thang": 7, "ngay": 21},
    {"wiki_title": "Phong trào Đồng khởi", "nam": 1960, "thang": 1, "ngay": 17},
    {"wiki_title": "Trận Ấp Bắc", "nam": 1963, "thang": 1, "ngay": 2},
    {"wiki_title": "Chiến dịch Bình Giã", "nam": 1964, "thang": 12, "ngay": 2},
    {"wiki_title": "Trận Vạn Tường", "nam": 1965, "thang": 8, "ngay": 18},
    {"wiki_title": "Sự kiện Tết Mậu Thân", "nam": 1968, "thang": 1, "ngay": 30},
    {"wiki_title": "Trận Thành cổ Quảng Trị", "nam": 1972, "thang": 6, "ngay": 28},
    {"wiki_title": "Chiến dịch Điện Biên Phủ trên không", "nam": 1972, "thang": 12, "ngay": 18},
    {"wiki_title": "Hiệp định Paris 1973", "nam": 1973, "thang": 1, "ngay": 27},
    {"wiki_title": "Chiến dịch Đường 14 – Phước Long", "nam": 1975, "thang": 1, "ngay": 6},
    {"wiki_title": "Chiến dịch Tây Nguyên", "nam": 1975, "thang": 3, "ngay": 4},
    {"wiki_title": "Chiến dịch Huế – Đà Nẵng", "nam": 1975, "thang": 3, "ngay": 21},
    {"wiki_title": "Trận Xuân Lộc", "nam": 1975, "thang": 4, "ngay": 9},
    {"wiki_title": "Chiến dịch Hồ Chí Minh", "nam": 1975, "thang": 4, "ngay": 30},
    {"wiki_title": "Đổi Mới", "nam": 1986, "thang": 12, "ngay": 15},
]

ROOT_CATEGORIES = [
    "Thể loại:Trận đánh trong lịch sử Việt Nam",
    "Thể loại:Chiến dịch trong Chiến tranh Việt Nam",
    "Thể loại:Chiến dịch trong Chiến tranh Đông Dương",
    "Thể loại:Khởi nghĩa Việt Nam",
    "Thể loại:Chiến tranh liên quan tới Việt Nam",
    "Thể loại:Sự kiện lịch sử Việt Nam",
]

IGNORE_KEYWORDS = ["Bản mẫu:", "Thể loại:", "Danh sách", "Cổng thông tin:", "Wikipedia:", "Chủ đề:"]
MAX_HISTORICAL_YEAR = 2020
CONTEMPORARY_OFFTOPIC_KEYWORDS = (
    "từ chức",
    "miễn nhiệm",
    "bãi nhiệm",
    "khởi tố",
    "bắt tạm giam",
    "đại án",
    "vụ án",
    "tham nhũng",
    "bê bối",
    "scandal",
    "covid-19",
    "đại dịch covid",
    "sea games",
    "aff cup",
    "asian cup",
    "đại hội thể thao",
    "bầu cử quốc hội khóa",
    "hoa hậu",
    "bão số ",
    "áp thấp nhiệt đới",
    "tai nạn giao thông",
    "sập cầu",
    "vụ cháy",
)
_TITLE_PAREN_RANGE_RE = re.compile(
    r"\([^)]*?(?<!\d)(\d{2,4})\s*(TCN|TrCN)?\s*[-–—]\s*(\d{2,4})\s*(TCN|TrCN)?\s*\)",
    re.IGNORECASE,
)
_TITLE_PAREN_SINGLE_RE = re.compile(
    r"\(\s*(\d{2,4})\s*(TCN|TrCN)?\s*\)",
    re.IGNORECASE,
)
_TITLE_TRAILING_RANGE_RE = re.compile(
    r"(?:,\s*|\s+)(1\d{3}|20[0-2]\d)\s*[-–—]\s*(1\d{3}|20[0-2]\d)\s*$",
    re.IGNORECASE,
)
_TITLE_TRAILING_YEAR_RE = re.compile(
    r"(?<!số\s)(?<!quân\s)(?<!đoàn\s)(?<!đường\s)(?<!lộ\s)(?:,\s*|\s+)(1\d{3}|20[0-2]\d)\s*$",
    re.IGNORECASE,
)
BAD_IMAGE_KEYWORDS = [
    "flag_of", "medals", "icon", "padlock", "question_book", "commons-logo",
    "stub", "ambox", "edit-ltr", "wikisource", "nuvola", "crystal_clear",
    "symbol", "co_hieu", "quoc_ky", "map_pointer", "wiktionary", "wikiquote",
    "emblem_of", "coat_of_arms", "disambig", "folder_hexagonal", "red_pog",
    "locator_dot", "bullseye", "speaker_icon", "loudspeaker",
]

# Mốc (tháng, ngày) bắt đầu giai đoạn MỚI tại các năm giao thời trùng nhau giữa 2 giai đoạn
_ERA_TRANSITION_CUTOFFS = {
    1945: (8, 19),   # Từ Cách mạng Tháng Tám 19/8/1945 -> Kháng chiến chống Pháp (VNDCCH)
    1954: (7, 22),   # Điện Biên Phủ (7/5) & Genève (21/7) thuộc Kháng chiến chống Pháp; sau 21/7 -> Chống Mỹ
    1975: (5, 1),    # Đại thắng 30/4/1975 và các chiến dịch mùa Xuân 1975 thuộc Kháng chiến chống Mỹ
    1986: (12, 15),  # Đại hội VI (15/12/1986) mở đầu Thời kỳ Đổi Mới & Hội nhập
}
# Các năm giao thời mà sự kiện không rõ tháng/ngày mặc định thuộc giai đoạn khép lại (kết thúc chiến tranh)
_PREFER_CLOSING_ERA_YEARS = {1954, 1975}


def crawl_category_recursive(
    category_title: str,
    depth: int = 2,
    visited_cats=None,
    collected_titles=None,
    max_pages: int = 20,
):
    if visited_cats is None:
        visited_cats = set()
    if collected_titles is None:
        collected_titles = set()
    if depth < 0 or category_title in visited_cats:
        return collected_titles

    visited_cats.add(category_title)
    cmcontinue = None
    pages_fetched = 0

    while pages_fetched < max_pages:
        params = {
            "action": "query",
            "list": "categorymembers",
            "cmtitle": category_title,
            "cmlimit": "max",
            "format": "json",
        }
        if cmcontinue:
            params["cmcontinue"] = cmcontinue

        try:
            res = requests.get(WIKI_API_URL, params=params, headers=HEADERS, timeout=15)
            if res.status_code != 200:
                break
            data = res.json()
            members = data.get("query", {}).get("categorymembers", [])
            for m in members:
                ns = m.get("ns")
                title = m.get("title", "")
                if any(title.startswith(kw) for kw in IGNORE_KEYWORDS if kw != "Thể loại:"):
                    continue
                if ns == 0:
                    collected_titles.add(title)
                elif ns == 14 and depth > 0:
                    time.sleep(0.15)
                    crawl_category_recursive(title, depth - 1, visited_cats, collected_titles, max_pages=max_pages)

            pages_fetched += 1
            cmcontinue = data.get("continue", {}).get("cmcontinue")
            if not cmcontinue:
                break
            time.sleep(0.1)
        except Exception as e:
            print(f"\n Lỗi quét thể loại '{category_title}': {e}")
            break

    return collected_titles


def is_valid_image_url(url: str) -> bool:
    if not url:
        return False
    lowered = url.lower()
    if any(bad in lowered for bad in BAD_IMAGE_KEYWORDS):
        return False
    clean_path = lowered.split("?", 1)[0]
    # Bỏ qua file âm thanh/video/tài liệu không phải ảnh hiển thị
    if clean_path.endswith((".ogg", ".ogv", ".webm", ".mp3", ".wav", ".pdf", ".tif", ".tiff")):
        return False
    return True


def is_valid_content_image(img_tag) -> bool:
    src = (img_tag.get("src") or "").lower()
    if not is_valid_image_url(src):
        return False
    width = img_tag.get("width")
    height = img_tag.get("height")
    if width and width.isdigit() and int(width) < 100:
        return False
    if height and height.isdigit() and int(height) < 75:
        return False
    return True


def safe_download_image_bytes(wiki_url: str):
    if not wiki_url:
        return None
    if wiki_url.startswith("//"):
        wiki_url = "https:" + wiki_url

    # Ưu tiên giữ nguyên URL gốc của Wikimedia nếu ảnh đã đủ rộng (>= 400px) để tránh 429/404 từ kích thước không chuẩn
    candidates = []
    px_match = re.search(r"/(\d+)px-", wiki_url)
    if px_match:
        orig_px = int(px_match.group(1))
        if orig_px >= 400:
            candidates.append(wiki_url)
            candidates.append(re.sub(r"/\d+px-", "/500px-", wiki_url))
        else:
            candidates.append(re.sub(r"/\d+px-", "/960px-", wiki_url))
            candidates.append(re.sub(r"/\d+px-", "/500px-", wiki_url))
            candidates.append(wiki_url)
    else:
        candidates.append(wiki_url)

    # Khử trùng lặp giữ nguyên thứ tự
    deduped = list(dict.fromkeys(candidates))

    for url in deduped:
        for attempt in range(2):
            try:
                res = requests.get(url, headers=HEADERS, timeout=15)
                if res.status_code == 429 and attempt == 0:
                    time.sleep(2.0)
                    continue
                ctype = (res.headers.get("Content-Type") or "").lower()
                if res.status_code == 200 and len(res.content) > 1000 and (not ctype or ctype.startswith("image/")):
                    return res.content
                break
            except Exception:
                break
    return None


def upload_image_to_cloudinary_strict(img_bytes, public_id: str) -> Optional[str]:
    if not img_bytes:
        return None
    try:
        response = cloudinary.uploader.upload(
            img_bytes,
            folder="lichsuvn_app/events",
            public_id=public_id,
            use_filename=False,
            unique_filename=False,
            overwrite=True,
            invalidate=True,
            timeout=15,
            resource_type="image",
            transformation=[
                {"width": 1200, "crop": "limit"},
                {"quality": "auto", "fetch_format": "auto"},
            ],
        )
        return response.get("secure_url")
    except Exception as e:
        logging.warning("Cloudinary upload failed for %s: %s", public_id, e)
        return None


def fetch_wiki_article_rich(title: str, max_link_pages: int = 5):
    # 1. Lấy thông tin cơ bản và phân trang đầy đủ liên kết nhân quả
    q_params = {
        "action": "query",
        "format": "json",
        "titles": title,
        "prop": "extracts|links|pageimages",
        "explaintext": True,
        "pllimit": "max",
        "piprop": "thumbnail",
        "pithumbsize": 1000,
        "redirects": 1,
    }
    res = requests.get(WIKI_API_URL, params=q_params, headers=HEADERS, timeout=15)
    res.raise_for_status()
    data = res.json()
    pages = data.get("query", {}).get("pages", {})

    page_info = None
    for pid, pinfo in pages.items():
        if pid != "-1":
            page_info = pinfo
            break
    if not page_info:
        return None

    actual_title = page_info.get("title", title)
    raw_extract = page_info.get("extract", "")
    links_set = {lk["title"] for lk in page_info.get("links", []) if lk.get("ns") == 0}
    pageimage_thumb = (page_info.get("thumbnail") or {}).get("source")

    plcontinue = data.get("continue", {}).get("plcontinue")
    link_pages = 1
    while plcontinue and link_pages < max_link_pages:
        l_params = {
            "action": "query",
            "format": "json",
            "titles": actual_title,
            "prop": "links",
            "pllimit": "max",
            "plcontinue": plcontinue,
        }
        l_res = requests.get(WIKI_API_URL, params=l_params, headers=HEADERS, timeout=15)
        if l_res.status_code != 200:
            break
        l_data = l_res.json()
        for pid, pinfo in l_data.get("query", {}).get("pages", {}).items():
            if pid != "-1":
                for lk in pinfo.get("links", []):
                    if lk.get("ns") == 0:
                        links_set.add(lk["title"])
        plcontinue = l_data.get("continue", {}).get("plcontinue")
        link_pages += 1

    # 2. Bóc tách HTML để lấy ngày tháng Infobox và các ảnh kèm vị trí ngữ cảnh
    p_params = {
        "action": "parse",
        "format": "json",
        "page": actual_title,
        "prop": "text",
        "redirects": 1,
    }
    infobox_date_text = ""
    inline_images = []

    try:
        p_res = requests.get(WIKI_API_URL, params=p_params, headers=HEADERS, timeout=15)
        if p_res.status_code == 200:
            html_content = p_res.json().get("parse", {}).get("text", {}).get("*", "")
            if html_content:
                soup = BeautifulSoup(html_content, "html.parser")

                infobox = soup.find("table", class_=lambda c: c and "infobox" in c)
                seen_img_keys: set[str] = set()

                def _img_dedup_key(raw_url: str) -> str:
                    base = raw_url.split("?", 1)[0].rsplit("/", 1)[-1]
                    return re.sub(r"^\d+px-", "", base).lower()

                if infobox:
                    for tr in infobox.find_all("tr"):
                        row_text = tr.get_text(" ", strip=True)
                        if any(k in row_text.lower() for k in ["thời gian", "ngày", "khởi sự"]):
                            infobox_date_text += " " + row_text
                    # Ưu tiên lấy ảnh đại diện trong bảng Infobox làm ảnh bìa đầu tiên
                    for img_tag in infobox.find_all("img"):
                        if is_valid_content_image(img_tag):
                            raw_src = img_tag.get("src")
                            if raw_src:
                                dkey = _img_dedup_key(raw_src)
                                if dkey not in seen_img_keys:
                                    seen_img_keys.add(dkey)
                                    inline_images.append(
                                        {
                                            "raw_src": raw_src,
                                            "caption": actual_title,
                                            "anchor_text": "",
                                            "section": "",
                                        }
                                    )
                                    break

                figures = soup.find_all(["figure", "div"], class_=lambda c: c and ("thumb" in c or "mw-halign" in c))
                for fig in figures:
                    img_tag = fig.find("img")
                    if img_tag and is_valid_content_image(img_tag):
                        raw_src = img_tag.get("src")
                        if not raw_src:
                            continue
                        dkey = _img_dedup_key(raw_src)
                        if dkey in seen_img_keys:
                            continue
                        seen_img_keys.add(dkey)
                        caption_tag = fig.find(["figcaption", "div"], class_=lambda c: c and "caption" in c) or fig.find("figcaption")
                        caption_text = clean_wiki_text(caption_tag.get_text(" ", strip=True)) if caption_tag else ""

                        prev_p = fig.find_previous("p")
                        anchor_text = ""
                        if prev_p:
                            p_clean = clean_wiki_text(prev_p.get_text(" ", strip=True))
                            if len(p_clean) >= 25:
                                anchor_text = p_clean[:50]

                        prev_heading = fig.find_previous(["h2", "h3"])
                        section_name = clean_wiki_text(prev_heading.get_text(" ", strip=True)) if prev_heading else ""

                        inline_images.append(
                            {
                                "raw_src": raw_src,
                                "caption": caption_text,
                                "anchor_text": anchor_text,
                                "section": section_name,
                            }
                        )
                        if len(inline_images) >= 10:
                            break

                # Fallback cuối: dùng ảnh đại diện pageimages chính chủ của Wikipedia nếu HTML không trích được ảnh nào
                if not inline_images and pageimage_thumb and is_valid_image_url(pageimage_thumb):
                    inline_images.append(
                        {
                            "raw_src": pageimage_thumb,
                            "caption": actual_title,
                            "anchor_text": "",
                            "section": "",
                        }
                    )
    except Exception:
        logging.warning("Không thể phân tích HTML của bài '%s'", actual_title, exc_info=True)

    return {
        "title": actual_title,
        "raw_text": raw_extract,
        "infobox_date_text": infobox_date_text.strip(),
        "inline_images": inline_images,
        "links": sorted(links_set),
    }


def extract_title_year_constraint(title: str) -> tuple[Optional[int], Optional[int]]:
    if not title:
        return None, None

    range_m = _TITLE_PAREN_RANGE_RE.search(title)
    if range_m:
        y1 = int(range_m.group(1))
        bce1 = bool(range_m.group(2))
        y2 = int(range_m.group(3))
        bce2 = bool(range_m.group(4))
        if bce2 and not bce1:
            bce1 = True
        s1 = -y1 if bce1 else y1
        s2 = -y2 if bce2 else y2
        low, high = (min(s1, s2), max(s1, s2))
        if -2879 <= low <= 2026 and -2879 <= high <= 2026:
            return low, high

    single_m = _TITLE_PAREN_SINGLE_RE.search(title)
    if single_m:
        y = int(single_m.group(1))
        signed_y = -y if single_m.group(2) else y
        if -2879 <= signed_y <= 2026:
            return signed_y, signed_y

    trail_range_m = _TITLE_TRAILING_RANGE_RE.search(title.strip())
    if trail_range_m:
        y1, y2 = int(trail_range_m.group(1)), int(trail_range_m.group(2))
        low, high = min(y1, y2), max(y1, y2)
        if 1000 <= low <= 2026 and 1000 <= high <= 2026:
            return low, high

    trail_m = _TITLE_TRAILING_YEAR_RE.search(title.strip())
    if trail_m:
        y = int(trail_m.group(1))
        if 1000 <= y <= 2026:
            return y, y

    return None, None


def is_offtopic_contemporary_title(title: str, year: Optional[int] = None) -> Optional[str]:
    if year is not None and year > MAX_HISTORICAL_YEAR:
        return f"year_after_{MAX_HISTORICAL_YEAR}"

    lowered = (title or "").strip().lower()
    if not lowered:
        return None

    # Chỉ áp dụng bộ từ khóa thời sự cho giai đoạn đương đại (>= 2000 hoặc không rõ năm) để không dính Vụ án Lệ Chi Viên (1442)...
    if year is None or year >= 2000:
        for kw in CONTEMPORARY_OFFTOPIC_KEYWORDS:
            if kw in lowered:
                return f"contemporary_keyword:{kw.strip()}"
    return None


def auto_detect_date(title: str, raw_text: str, infobox_date_text: str = ""):
    """Nhận diện mốc (năm, tháng, ngày): ưu tiên khóa năm rõ trên tiêu đề, rồi mới bóc tháng/ngày từ Infobox và đoạn mở đầu."""
    min_title_y, max_title_y = extract_title_year_constraint(title or "")
    single_title_year = min_title_y if (min_title_y is not None and min_title_y == max_title_y) else None
    default_year = min_title_y

    # Ưu tiên 1: Infobox (chính xác nhất cho ngày/tháng)
    year, month, day = (None, None, None)
    if infobox_date_text and infobox_date_text.strip():
        ib_y, ib_m, ib_d = parse_historical_date(infobox_date_text, default_year=default_year)
        if single_title_year is not None:
            year = single_title_year
            # Chỉ giữ tháng/ngày của Infobox nếu cùng năm với tiêu đề (tránh lấy 24/01/1376 gán cho Trận Đồ Bàn (1377))
            if ib_y is None or ib_y == single_title_year:
                month, day = ib_m, ib_d
        else:
            year, month, day = ib_y, ib_m, ib_d

    # Ưu tiên 2: Nếu còn thiếu trường nào, chỉ đọc tối đa 300 ký tự đầu của đoạn mở đầu
    if year is None or month is None:
        lead_snippet = (raw_text or "").strip().split("\n\n", 1)[0][:300]
        lead_y, lead_m, lead_d = parse_historical_date(lead_snippet, default_year=year or default_year)
        if single_title_year is not None:
            year = single_title_year
            if month is None and lead_m is not None and (lead_y is None or lead_y == single_title_year):
                month = lead_m
                if day is None:
                    day = lead_d
        else:
            if year is None:
                year = lead_y
            if month is None and lead_m is not None:
                month = lead_m
                if day is None:
                    day = lead_d

    if year is None:
        year = default_year

    # Nếu tiêu đề có khoảng năm (VD: 1367–1396) nhưng parser bắt năm nằm ngoài khoảng -> khóa về năm khởi đầu
    if (
        min_title_y is not None
        and max_title_y is not None
        and min_title_y < max_title_y
        and year is not None
        and not (min_title_y <= year <= max_title_y)
    ):
        year = min_title_y
        month, day = None, None

    if year is not None and (-2879 <= year <= 2026):
        return year, month, day
    return default_year, None, None


def find_era_id(year: int, eras_list, month: Optional[int] = None, day: Optional[int] = None) -> Optional[int]:
    matching = [e for e in eras_list if e.nam_bat_dau <= year <= e.nam_ket_thuc]
    if not matching:
        return None
    if len(matching) == 1:
        return matching[0].id

    # Sắp xếp tất định: matching[0] là giai đoạn cũ (khép lại), matching[-1] là giai đoạn mới (mở đầu)
    matching.sort(key=lambda x: (x.nam_bat_dau, x.nam_ket_thuc, x.id))
    closing_era = matching[0]
    opening_era = matching[-1]

    cutoff = _ERA_TRANSITION_CUTOFFS.get(year)
    if cutoff is not None:
        if month is not None:
            event_md = (month, day if day is not None else 1)
            return opening_era.id if event_md >= cutoff else closing_era.id
        return closing_era.id if year in _PREFER_CLOSING_ERA_YEARS else opening_era.id

    if year in _PREFER_CLOSING_ERA_YEARS:
        return closing_era.id
    if month is not None and month <= 6:
        return closing_era.id
    return opening_era.id


def inject_inline_images_into_detail(detail_text: str, uploaded_inline_list: list) -> str:
    if not uploaded_inline_list:
        return detail_text

    result_text = detail_text
    unplaced_tags = []

    for item in uploaded_inline_list:
        tag_str = f"\n\n[[IMAGE:{item['cloud_url']}|{item['caption']}]]\n\n"
        placed = False

        anchor = item.get("anchor_text")
        if anchor and anchor in result_text:
            pos = result_text.find(anchor)
            next_newline = result_text.find("\n\n", pos)
            if next_newline != -1:
                result_text = result_text[:next_newline] + tag_str + result_text[next_newline:]
                placed = True
            else:
                result_text += tag_str
                placed = True

        if not placed:
            sec = item.get("section", "").replace("=", "").strip()
            if sec and sec in result_text:
                pattern = re.compile(rf"(==+\s*{re.escape(sec)}\s*==+)")
                if pattern.search(result_text):
                    result_text = pattern.sub(lambda m: f"{m.group(1)}{tag_str}", result_text, count=1)
                    placed = True

        if not placed:
            unplaced_tags.append(tag_str)

    if unplaced_tags:
        paras = result_text.split("\n\n")
        insert_pos = min(2, len(paras))
        paras.insert(insert_pos, "".join(unplaced_tags).strip())
        result_text = "\n\n".join(paras)

    return result_text


def upsert_event_and_media(db, eras, wiki_data, year, month, day, title_to_event_obj, event_links_map):
    actual_title = wiki_data["title"]
    clean_text = clean_wiki_text(wiki_data["raw_text"])
    if len(clean_text) < 80:
        return

    summary, detail = split_summary_and_detail(clean_text)
    era_id = find_era_id(year, eras, month=month, day=day)

    existing_event = db.query(SuKien).filter(SuKien.ten_sukien == actual_title).first()
    if existing_event:
        existing_event.id_giai_doan = era_id
        existing_event.nam_dien_ra = year
        existing_event.thang_dien_ra = month if month is not None else existing_event.thang_dien_ra
        existing_event.ngay_dien_ra = day if day is not None else existing_event.ngay_dien_ra
        existing_event.noi_dung_tom_tat = summary
        event_obj = existing_event
    else:
        event_obj = SuKien(
            id_giai_doan=era_id,
            ten_sukien=actual_title,
            nam_dien_ra=year,
            thang_dien_ra=month,
            ngay_dien_ra=day,
            noi_dung_tom_tat=summary,
            noi_dung_chi_tiet=detail,
        )
        db.add(event_obj)
        db.flush()

    raw_inline_images = wiki_data.get("inline_images", [])
    uploaded_inline = []
    # Đẩy toàn bộ tối đa 10 ảnh lên Cloudinary trước, tránh xóa ảnh cũ nếu mạng/Cloudinary lỗi giữa chừng
    for idx_img, in_img in enumerate(raw_inline_images, 1):
        img_bytes = safe_download_image_bytes(in_img["raw_src"])
        if not img_bytes:
            continue

        public_id = build_event_image_id(
            event_id=event_obj.id,
            event_title=f"{actual_title}_img{idx_img}",
            event_year=year,
        )

        cloud_url = upload_image_to_cloudinary_strict(img_bytes, public_id)
        if cloud_url:
            uploaded_inline.append(
                {
                    "cloud_url": cloud_url,
                    "caption": in_img["caption"],
                    "anchor_text": in_img["anchor_text"],
                    "section": in_img["section"],
                }
            )

    # Chỉ thay thế danh sách ảnh cũ khi có ảnh mới hợp lệ (hoặc bài gốc thực sự không có ảnh)
    if uploaded_inline or not raw_inline_images:
        db.query(Media).filter_by(id_sukien=event_obj.id, loai_media="IMAGE").delete()
        for idx_up, up_item in enumerate(uploaded_inline):
            db.add(
                Media(
                    id_sukien=event_obj.id,
                    loai_media="IMAGE",
                    url_link=up_item["cloud_url"],
                    tieu_de=up_item["caption"],
                    is_thumbnail=(idx_up == 0),
                )
            )
        event_obj.noi_dung_chi_tiet = inject_inline_images_into_detail(detail, uploaded_inline)
    elif not existing_event or "[[IMAGE:" not in (existing_event.noi_dung_chi_tiet or ""):
        event_obj.noi_dung_chi_tiet = detail

    title_to_event_obj[actual_title] = event_obj
    event_links_map[event_obj.id] = wiki_data["links"]
    db.commit()


def run_full_crawler():
    db = SessionLocal()
    try:
        eras = (
            db.query(GiaiDoanLichSu)
            .order_by(GiaiDoanLichSu.nam_bat_dau.asc(), GiaiDoanLichSu.id.asc())
            .all()
        )

        title_to_event_obj = {}
        event_links_map = {}
        processed_titles = set()

        # BƯỚC 1: Quét Hạt giống Cốt lõi
        total_seeds = len(CORE_SEED_EVENTS)
        for idx, item in enumerate(CORE_SEED_EVENTS, 1):
            w_title = item["wiki_title"]
            sys.stdout.write(f"\r [Bước 1/3 - Hạt giống] Đang xử lý: {idx}/{total_seeds} ({w_title[:30]:<30})")
            sys.stdout.flush()
            if w_title in processed_titles:
                continue
            try:
                wiki_data = fetch_wiki_article_rich(w_title)
                if wiki_data and wiki_data["raw_text"]:
                    _, m, d = auto_detect_date(wiki_data["title"], wiki_data["raw_text"], wiki_data["infobox_date_text"])
                    final_m = item["thang"] if item["thang"] is not None else m
                    final_d = item["ngay"] if item["ngay"] is not None else d

                    upsert_event_and_media(
                        db,
                        eras,
                        wiki_data,
                        item["nam"],
                        final_m,
                        final_d,
                        title_to_event_obj,
                        event_links_map,
                    )
                    processed_titles.add(w_title)
                    processed_titles.add(wiki_data["title"])
                time.sleep(0.15)
            except Exception as e:
                db.rollback()
                print(f"\n Lỗi tại hạt giống '{w_title}': {e}")

        # BƯỚC 2: Quét Cây Thể loại
        sys.stdout.write("\r [Bước 2/3 - Cây thể loại] Đang quét các nhánh sự kiện trên Wiki...                 ")
        sys.stdout.flush()
        discovered_titles = set()
        for root_cat in ROOT_CATEGORIES:
            crawl_category_recursive(root_cat, depth=2, collected_titles=discovered_titles)

        remaining_titles = [t for t in discovered_titles if t not in processed_titles]
        total_rem = len(remaining_titles)

        for idx, t in enumerate(remaining_titles, 1):
            sys.stdout.write(f"\r [Bước 2/3 - Sự kiện nhánh] Đang xử lý: {idx}/{total_rem} ({t[:30]:<30})")
            sys.stdout.flush()
            if t in processed_titles:
                continue
            try:
                wiki_data = fetch_wiki_article_rich(t)
                if not wiki_data or not wiki_data["raw_text"]:
                    continue

                actual_title = wiki_data["title"]
                if actual_title in processed_titles:
                    continue

                year, month, day = auto_detect_date(actual_title, wiki_data["raw_text"], wiki_data["infobox_date_text"])
                if year is None or is_offtopic_contemporary_title(actual_title, year):
                    continue

                upsert_event_and_media(
                    db,
                    eras,
                    wiki_data,
                    year,
                    month,
                    day,
                    title_to_event_obj,
                    event_links_map,
                )
                processed_titles.add(t)
                processed_titles.add(actual_title)
                time.sleep(0.15)
            except Exception as e:
                db.rollback()
                print(f"\n Lỗi tại sự kiện nhánh '{t}': {e}")

        # BƯỚC 3: Nối mạng lưới Nhân - Quả (ghép cả các sự kiện đã tồn tại trong DB từ đợt chạy trước)
        sys.stdout.write("\r [Bước 3/3 - Liên kết] Đang ghép nối quan hệ Nhân - Quả...                           ")
        sys.stdout.flush()
        all_db_events = {
            ev.ten_sukien: ev
            for ev in db.query(SuKien.id, SuKien.ten_sukien, SuKien.nam_dien_ra, SuKien.id_giai_doan).all()
        }
        all_db_events.update(title_to_event_obj)

        existing_links_set = {
            (r.id_sukien_goc, r.id_sukien_lien_quan)
            for r in db.query(LienKetSuKien.id_sukien_goc, LienKetSuKien.id_sukien_lien_quan).all()
        }

        new_links_batch = []
        for source_event in list(title_to_event_obj.values()):
            for target_title in event_links_map.get(source_event.id, []):
                target_event = all_db_events.get(target_title)
                if not target_event or source_event.id == target_event.id:
                    continue
                if not is_valid_causal_link(
                    source_event.nam_dien_ra,
                    target_event.nam_dien_ra,
                    source_event.id_giai_doan,
                    target_event.id_giai_doan,
                ):
                    continue

                pair = (source_event.id, target_event.id)
                if pair not in existing_links_set:
                    existing_links_set.add(pair)
                    if target_event.nam_dien_ra < source_event.nam_dien_ra:
                        loai = "TIEN_DE"
                    elif target_event.nam_dien_ra > source_event.nam_dien_ra:
                        loai = "KET_QUA"
                    else:
                        loai = "DONG_THOI"

                    new_links_batch.append(
                        LienKetSuKien(
                            id_sukien_goc=source_event.id,
                            id_sukien_lien_quan=target_event.id,
                            loai_lien_ket=loai,
                        )
                    )

        if new_links_batch:
            db.bulk_save_objects(new_links_batch)
            db.commit()

        print(f"\n HOÀN TẤT TOÀN DIỆN! Đã xử lý {len(title_to_event_obj)} sự kiện kèm kho ảnh Cloudinary đa vị trí.")

    except Exception as e:
        db.rollback()
        print(f"\n Lỗi dừng hệ thống: {e}")
    finally:
        db.close()


if __name__ == "__main__":
    run_full_crawler()
