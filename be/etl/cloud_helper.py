import re
import unicodedata
from typing import Optional


def slugify_vietnamese(text: str) -> str:
    if not text:
        return "su_kien"
    text = re.sub(r"[đĐ]", "d", text)
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^a-zA-Z0-9]+", "_", text.lower()).strip("_")
    return text[:60].rstrip("_")


def build_event_image_id(event_id: int, event_title: str, event_year: Optional[int] = None) -> str:
    slug = slugify_vietnamese(event_title)
    year_suffix = (
        f"_{abs(event_year)}tcn"
        if (event_year and event_year < 0)
        else (f"_{event_year}" if event_year else "")
    )
    if year_suffix and slug.endswith(str(abs(event_year))):
        year_suffix = ""
    return f"sk_{event_id:04d}_{slug}{year_suffix}"


# Giữ tên cũ tương thích với caller hiện tại
build_event_Image_id = build_event_image_id
