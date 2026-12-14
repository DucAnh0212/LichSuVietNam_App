import glob
import json
import os
import re
import sys
from typing import Dict, Iterable, List, Optional, Tuple

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy.orm import Session, sessionmaker
from database_config import (
    Base,
    CauHoiOnTap,
    CauHoiQuiz,
    SuKien,
    TUNG_TABLES,
    engine,
    quiz_engine,
)

# Mỗi mục gồm: câu hỏi, 4 đáp án, đáp án đúng, giải thích, cùng từ khóa/năm để tự động ánh xạ sang su_kien.id
SEED_EVENT_QUIZ_ITEMS: List[dict] = [
    {
        "event_year": 40,
        "keywords": ["Hai Bà Trưng", "Trưng Trắc"],
        "cau_hoi": "Cuộc khởi nghĩa Hai Bà Trưng năm 40 nổ ra nhằm chống lại ách đô hộ của triều đại nào?",
        "dap_an_a": "Nhà Tần",
        "dap_an_b": "Nhà Đông Hán",
        "dap_an_c": "Nhà Đường",
        "dap_an_d": "Nhà Tống",
        "dap_an_dung": "B",
        "giai_thich": "Năm 40, Trưng Trắc và Trưng Nhị phất cờ khởi nghĩa ở Hát Môn, đánh đuổi Thái thú Tô Định của nhà Đông Hán.",
    },
    {
        "event_year": 545,
        "keywords": ["Tiền Lý", "Vạn Xuân", "Lý Bí"],
        "cau_hoi": "Sau khi đánh đuổi quân Lương năm 544, Lý Bí lên ngôi và đặt quốc hiệu là gì?",
        "dap_an_a": "Đại Cồ Việt",
        "dap_an_b": "Đại Việt",
        "dap_an_c": "Vạn Xuân",
        "dap_an_d": "Đại Ngu",
        "dap_an_dung": "C",
        "giai_thich": "Lý Bí xưng là Lý Nam Đế và đặt quốc hiệu Vạn Xuân với mong muốn đất nước trường tồn.",
    },
    {
        "event_year": 938,
        "keywords": ["Bạch Đằng", "Ngô Quyền"],
        "cau_hoi": "Chiến thắng Bạch Đằng năm 938 của Ngô Quyền đã đánh bại quân xâm lược nào?",
        "dap_an_a": "Quân Nam Hán",
        "dap_an_b": "Quân Tống",
        "dap_an_c": "Quân Nguyên - Mông",
        "dap_an_d": "Quân Minh",
        "dap_an_dung": "A",
        "giai_thich": "Ngô Quyền dùng trận địa cọc ngầm trên sông Bạch Đằng đánh tan thủy quân Nam Hán do Lưu Hoằng Tháo chỉ huy.",
    },
    {
        "event_year": 938,
        "keywords": ["Bạch Đằng", "Ngô Quyền"],
        "cau_hoi": "Ý nghĩa lịch sử to lớn nhất của chiến thắng Bạch Đằng năm 938 là gì?",
        "dap_an_a": "Mở đầu công cuộc dời đô về Thăng Long",
        "dap_an_b": "Chấm dứt hơn 1.000 năm Bắc thuộc, mở ra kỷ nguyên độc lập lâu dài",
        "dap_an_c": "Thống nhất Đàng Trong và Đàng Ngoài",
        "dap_an_d": "Đánh bại hoàn toàn quân Thanh",
        "dap_an_dung": "B",
        "giai_thich": "Chiến thắng năm 938 đặt dấu chấm hết cho thời kỳ Bắc thuộc, mở ra thời đại phong kiến độc lập tự chủ.",
    },
    {
        "event_year": 968,
        "keywords": ["Đinh Bộ Lĩnh", "12 sứ quân", "Đại Cồ Việt"],
        "cau_hoi": "Sau khi dẹp loạn 12 sứ quân năm 968, Đinh Bộ Lĩnh đóng đô ở đâu?",
        "dap_an_a": "Cổ Loa",
        "dap_an_b": "Thăng Long",
        "dap_an_c": "Hoa Lư",
        "dap_an_d": "Phú Xuân",
        "dap_an_dung": "C",
        "giai_thich": "Đinh Tiên Hoàng lên ngôi năm 968, đặt quốc hiệu Đại Cồ Việt và định đô tại Hoa Lư (Ninh Bình).",
    },
    {
        "event_year": 1010,
        "keywords": ["dời đô", "Thăng Long", "Lý Thái Tổ"],
        "cau_hoi": "Ai là người ban Chiếu dời đô từ Hoa Lư ra thành Đại La và đổi tên thành Thăng Long năm 1010?",
        "dap_an_a": "Lý Thái Tổ (Lý Công Uẩn)",
        "dap_an_b": "Lý Thánh Tông",
        "dap_an_c": "Lý Thường Kiệt",
        "dap_an_d": "Trần Thái Tông",
        "dap_an_dung": "A",
        "giai_thich": "Mùa thu năm 1010, vua Lý Thái Tổ ban Chiếu dời đô ra Đại La và đổi tên là Thăng Long.",
    },
    {
        "event_year": 1288,
        "keywords": ["Bạch Đằng", "Trần Hưng Đạo", "Nguyên"],
        "cau_hoi": "Vị tổng chỉ huy quân dân nhà Trần trong chiến thắng Bạch Đằng năm 1288 là ai?",
        "dap_an_a": "Trần Quang Khải",
        "dap_an_b": "Trần Quốc Tuấn (Hưng Đạo Vương)",
        "dap_an_c": "Phạm Ngũ Lão",
        "dap_an_d": "Trần Nhật Duật",
        "dap_an_dung": "B",
        "giai_thich": "Hưng Đạo Đại Vương Trần Quốc Tuấn lãnh đạo quân dân Đại Việt đánh bại thủy quân nhà Nguyên trên sông Bạch Đằng năm 1288.",
    },
    {
        "event_year": 1428,
        "keywords": ["Lam Sơn", "Lê Lợi", "Bình Ngô"],
        "cau_hoi": "Tác phẩm nổi tiếng do Nguyễn Trãi soạn thảo tổng kết thắng lợi của khởi nghĩa Lam Sơn là gì?",
        "dap_an_a": "Nam quốc sơn hà",
        "dap_an_b": "Hịch tướng sĩ",
        "dap_an_c": "Bình Ngô đại cáo",
        "dap_an_d": "Chiếu dời đô",
        "dap_an_dung": "C",
        "giai_thich": "Năm 1428, Nguyễn Trãi thay lời Lê Lợi viết Bình Ngô đại cáo tuyên bố nền độc lập của Đại Việt.",
    },
    {
        "event_year": 1789,
        "keywords": ["Ngọc Hồi", "Đống Đa", "Quang Trung"],
        "cau_hoi": "Chiến thắng Ngọc Hồi - Đống Đa đầu xuân năm Kỷ Dậu (1789) do ai trực tiếp chỉ huy?",
        "dap_an_a": "Nguyễn Nhạc",
        "dap_an_b": "Quang Trung (Nguyễn Huệ)",
        "dap_an_c": "Nguyễn Lữ",
        "dap_an_d": "Trần Quang Diệu",
        "dap_an_dung": "B",
        "giai_thich": "Vua Quang Trung - Nguyễn Huệ chỉ huy cuộc hành quân thần tốc đánh tan 29 vạn quân Thanh vào Tết Kỷ Dậu 1789.",
    },
    {
        "event_year": 1945,
        "keywords": ["Cách mạng Tháng Tám", "Tuyên ngôn Độc lập", "1945"],
        "cau_hoi": "Ngày 2/9/1945 tại Quảng trường Ba Đình, Chủ tịch Hồ Chí Minh đã đọc văn kiện lịch sử nào?",
        "dap_an_a": "Lời kêu gọi toàn quốc kháng chiến",
        "dap_an_b": "Cương lĩnh chính trị đầu tiên",
        "dap_an_c": "Tuyên ngôn Độc lập",
        "dap_an_d": "Hiệp định Sơ bộ",
        "dap_an_dung": "C",
        "giai_thich": "Ngày 2/9/1945, Chủ tịch Hồ Chí Minh đọc Tuyên ngôn Độc lập khai sinh nước Việt Nam Dân chủ Cộng hòa.",
    },
    {
        "event_year": 1954,
        "keywords": ["Điện Biên Phủ"],
        "cau_hoi": "Chiến dịch Điện Biên Phủ giành thắng lợi hoàn toàn vào ngày tháng năm nào?",
        "dap_an_a": "13/03/1954",
        "dap_an_b": "07/05/1954",
        "dap_an_c": "21/07/1954",
        "dap_an_d": "10/10/1954",
        "dap_an_dung": "B",
        "giai_thich": "Chiều 07/05/1954, lá cờ Quyết chiến Quyết thắng tung bay trên nóc hầm tướng De Castries, kết thúc 56 ngày đêm chiến dịch.",
    },
    {
        "event_year": 1975,
        "keywords": ["Chiến dịch Hồ Chí Minh", "Giải phóng miền Nam", "1975"],
        "cau_hoi": "Sự kiện nào đánh dấu thắng lợi hoàn toàn của cuộc kháng chiến chống Mỹ, thống nhất đất nước?",
        "dap_an_a": "Chiến thắng Đường 9 - Nam Lào",
        "dap_an_b": "Hiệp định Paris năm 1973",
        "dap_an_c": "Đại thắng mùa Xuân ngày 30/04/1975",
        "dap_an_d": "Tổng tuyển cử năm 1976",
        "dap_an_dung": "C",
        "giai_thich": "11 giờ 30 phút ngày 30/04/1975, Chiến dịch Hồ Chí Minh toàn thắng, non sông thu về một mối.",
    },
    {
        "event_year": 1986,
        "keywords": ["Đổi Mới"],
        "cau_hoi": "Đường lối Đổi Mới toàn diện đất nước ở Việt Nam được đề ra tại Đại hội Đảng lần thứ mấy (năm 1986)?",
        "dap_an_a": "Đại hội IV",
        "dap_an_b": "Đại hội V",
        "dap_an_c": "Đại hội VI",
        "dap_an_d": "Đại hội VII",
        "dap_an_dung": "C",
        "giai_thich": "Đại hội đại biểu toàn quốc lần thứ VI (12/1986) chính thức khởi xướng đường lối Đổi Mới.",
    },
]

SEED_REVIEW_QUESTIONS: List[dict] = [
    {
        "event_year": -700,
        "keywords": ["Văn Lang", "Hùng"],
        "cau_hoi": "Nhà nước đầu tiên trong lịch sử Việt Nam do các Vua Hùng dựng lên có tên là gì?",
        "dap_an_a": "Âu Lạc",
        "dap_an_b": "Văn Lang",
        "dap_an_c": "Vạn Xuân",
        "dap_an_d": "Đại Việt",
        "dap_an_dung": "B",
        "giai_thich": "Các Vua Hùng lập ra nhà nước Văn Lang với kinh đô đặt tại Phong Châu.",
    },
    {
        "event_year": -257,
        "keywords": ["Âu Lạc", "An Dương Vương"],
        "cau_hoi": "An Dương Vương đã hợp nhất hai bộ tộc nào để lập nên nhà nước Âu Lạc?",
        "dap_an_a": "Âu Việt và Lạc Việt",
        "dap_an_b": "Lạc Việt và Chăm Pa",
        "dap_an_c": "Tây Âu và Nam Việt",
        "dap_an_d": "Mường và Kinh",
        "dap_an_dung": "A",
        "giai_thich": "Thục Phán (An Dương Vương) hợp nhất người Âu Việt và Lạc Việt lập nên nước Âu Lạc.",
    },
    {
        "event_year": 40,
        "keywords": ["Hai Bà Trưng"],
        "cau_hoi": "Ai là hai nữ anh hùng lãnh đạo cuộc khởi nghĩa đầu tiên thời Bắc thuộc năm 40 sau Công nguyên?",
        "dap_an_a": "Bà Triệu và Bùi Thị Xuân",
        "dap_an_b": "Trưng Trắc và Trưng Nhị",
        "dap_an_c": "Dương Vân Nga và Ỷ Lan",
        "dap_an_d": "Nguyễn Thị Minh Khai và Võ Thị Sáu",
        "dap_an_dung": "B",
        "giai_thich": "Hai Bà Trưng (Trưng Trắc, Trưng Nhị) lãnh đạo nhân dân đánh đổ chính quyền đô hộ Đông Hán năm 40.",
    },
    {
        "event_year": 248,
        "keywords": ["Bà Triệu"],
        "cau_hoi": "Câu nói nổi tiếng 'Tôi muốn cưỡi cơn gió mạnh, đạp luồng sóng dữ...' gắn liền với nhân vật lịch sử nào?",
        "dap_an_a": "Trưng Trắc",
        "dap_an_b": "Triệu Thị Trinh (Bà Triệu)",
        "dap_an_c": "Lê Chân",
        "dap_an_d": "Thánh Thiên",
        "dap_an_dung": "B",
        "giai_thich": "Năm 248, Bà Triệu phất cờ khởi nghĩa chống quân Ngô ở vùng Thanh Hóa với ý chí quật cường.",
    },
    {
        "event_year": 905,
        "keywords": ["Khúc Thừa Dụ"],
        "cau_hoi": "Ai là người đặt nền móng đầu tiên cho quyền tự chủ của người Việt vào năm 905?",
        "dap_an_a": "Khúc Thừa Dụ",
        "dap_an_b": "Dương Đình Nghệ",
        "dap_an_c": "Ngô Quyền",
        "dap_an_d": "Phùng Hưng",
        "dap_an_dung": "A",
        "giai_thich": "Năm 905, Khúc Thừa Dụ tiến vào Tống Bình, tự xưng Tiết độ sứ, mở đầu thời kỳ tự chủ họ Khúc.",
    },
    {
        "event_year": 938,
        "keywords": ["Bạch Đằng", "Ngô Quyền"],
        "cau_hoi": "Vũ khí/chiến thuật đặc biệt nào giúp Ngô Quyền đánh tan quân Nam Hán năm 938?",
        "dap_an_a": "Hỏa công trên sông",
        "dap_an_b": "Trận địa cọc gỗ vạt nhọn bịt sắt cắm ngầm lợi dụng thủy triều",
        "dap_an_c": "Vườn không nhà trống",
        "dap_an_d": "Đánh úp bằng kỵ binh",
        "dap_an_dung": "B",
        "giai_thich": "Ngô Quyền cho đóng cọc gỗ đầu nhọn bịt sắt ở cửa sông Bạch Đằng và nhử thuyền địch vào lúc nước rút.",
    },
    {
        "event_year": 981,
        "keywords": ["Lê Hoàn", "Bạch Đằng", "Tiền Lê"],
        "cau_hoi": "Dưới thời Tiền Lê, vị vua nào trực tiếp lãnh đạo quân dân đánh bại quân Tống xâm lược năm 981?",
        "dap_an_a": "Đinh Toàn",
        "dap_an_b": "Lê Hoàn (Lê Đại Hành)",
        "dap_an_c": "Lý Công Uẩn",
        "dap_an_d": "Phạm Cự Lượng",
        "dap_an_dung": "B",
        "giai_thich": "Lê Hoàn lên ngôi (Lê Đại Hành) và tổ chức kháng chiến thắng lợi chống quân Tống xâm lược năm 981.",
    },
    {
        "event_year": 1054,
        "keywords": ["Đại Việt", "Nhà Lý"],
        "cau_hoi": "Quốc hiệu 'Đại Việt' lần đầu tiên được đặt dưới triều đại nào (năm 1054)?",
        "dap_an_a": "Nhà Đinh",
        "dap_an_b": "Nhà Tiền Lê",
        "dap_an_c": "Nhà Lý (vua Lý Thánh Tông)",
        "dap_an_d": "Nhà Trần",
        "dap_an_dung": "C",
        "giai_thich": "Năm 1054, vua Lý Thánh Tông đổi quốc hiệu từ Đại Cồ Việt sang Đại Việt.",
    },
    {
        "event_year": 1077,
        "keywords": ["Như Nguyệt", "Lý Thường Kiệt"],
        "cau_hoi": "Bài thơ thần 'Nam quốc sơn hà' gắn với phòng tuyến nào trong cuộc kháng chiến chống Tống năm 1077?",
        "dap_an_a": "Phòng tuyến sông Bạch Đằng",
        "dap_an_b": "Phòng tuyến sông Như Nguyệt (sông Cầu)",
        "dap_an_c": "Phòng tuyến Chi Lăng",
        "dap_an_d": "Phòng tuyến Rạch Gầm - Xoài Mút",
        "dap_an_dung": "B",
        "giai_thich": "Lý Thường Kiệt cho lập phòng tuyến sông Như Nguyệt, chặn đứng và đánh tan quân Tống do Quách Quỳ chỉ huy.",
    },
    {
        "event_year": 1258,
        "keywords": ["Nguyên", "Nhà Trần"],
        "cau_hoi": "Quân dân nhà Trần đã giành thắng lợi trước đế quốc Nguyên - Mông bao nhiêu lần trong thế kỷ XIII?",
        "dap_an_a": "1 lần",
        "dap_an_b": "2 lần",
        "dap_an_c": "3 lần (1258, 1285, 1287-1288)",
        "dap_an_d": "4 lần",
        "dap_an_dung": "C",
        "giai_thich": "Triều Trần lập kỳ tích 3 lần đánh bại quân xâm lược Mông - Nguyên vào các năm 1258, 1285 và 1287-1288.",
    },
    {
        "event_year": 1285,
        "keywords": ["Diên Hồng", "Trần"],
        "cau_hoi": "Hội nghị nào dưới thời Trần thể hiện tinh thần đoàn kết 'Quyết chiến' của các bô lão cả nước?",
        "dap_an_a": "Hội nghị Bình Than",
        "dap_an_b": "Hội nghị Diên Hồng",
        "dap_an_c": "Hội thề Lũng Nhai",
        "dap_an_d": "Hội nghị Tân Trào",
        "dap_an_dung": "B",
        "giai_thich": "Đầu năm 1285, Thượng hoàng Trần Thánh Tông triệu tập Hội nghị Diên Hồng hỏi ý kiến các phụ lão về việc đánh hay hòa.",
    },
    {
        "event_year": 1400,
        "keywords": ["Nhà Hồ", "Hồ Quý Ly"],
        "cau_hoi": "Nhà Hồ do Hồ Quý Ly lập ra năm 1400 đã sử dụng loại tiền mới nào đầu tiên trong lịch sử Việt Nam?",
        "dap_an_a": "Tiền đồng Thái Bình",
        "dap_an_b": "Tiền giấy Thông bảo hội sao",
        "dap_an_c": "Tiền bạc nguyên bảo",
        "dap_an_d": "Tiền kẽm Minh Mạng",
        "dap_an_dung": "B",
        "giai_thich": "Hồ Quý Ly thực hiện nhiều cải cách táo bạo, trong đó phát hành tiền giấy Thông bảo hội sao sớm nhất ở Việt Nam.",
    },
    {
        "event_year": 1427,
        "keywords": ["Chi Lăng", "Xương Giang", "Lam Sơn"],
        "cau_hoi": "Chiến thắng quyết định buộc tướng Minh Vương Thông phải xin giảng hòa ở Hội thề Đông Quan cuối năm 1427 là gì?",
        "dap_an_a": "Chiến thắng Chi Lăng - Xương Giang",
        "dap_an_b": "Chiến thắng Tốt Động - Chúc Động",
        "dap_an_c": "Chiến thắng Bạch Đằng",
        "dap_an_d": "Chiến thắng Hàm Tử",
        "dap_an_dung": "A",
        "giai_thich": "Thắng lợi Chi Lăng - Xương Giang tiêu diệt hơn 10 vạn viện binh Liễu Thăng, buộc quân Minh đầu hàng.",
    },
    {
        "event_year": 1483,
        "keywords": ["Hồng Đức", "Lê Thánh Tông"],
        "cau_hoi": "Bộ luật tiêu biểu dưới triều vua Lê Thánh Tông có tên gọi phổ biến là gì?",
        "dap_an_a": "Hình thư",
        "dap_an_b": "Hình luật",
        "dap_an_c": "Quốc triều hình luật (Luật Hồng Đức)",
        "dap_an_d": "Hoàng Việt luật lệ",
        "dap_an_dung": "C",
        "giai_thich": "Quốc triều hình luật (Luật Hồng Đức) là bộ luật tiến bộ bậc nhất thời phong kiến Việt Nam.",
    },
    {
        "event_year": 1785,
        "keywords": ["Rạch Gầm", "Xoài Mút", "Tây Sơn"],
        "cau_hoi": "Năm 1785, nghĩa quân Tây Sơn đánh tan 5 vạn quân Xiêm tại trận thủy chiến nào?",
        "dap_an_a": "Ngọc Hồi - Đống Đa",
        "dap_an_b": "Rạch Gầm - Xoài Mút",
        "dap_an_c": "Bạch Đằng",
        "dap_an_d": "Cửa Đại",
        "dap_an_dung": "B",
        "giai_thich": "Tháng 1/1785, Nguyễn Huệ phục binh trên sông Tiền đoạn Rạch Gầm - Xoài Mút tiêu diệt gọn quân Xiêm.",
    },
    {
        "event_year": 1930,
        "keywords": ["Đảng Cộng sản", "1930"],
        "cau_hoi": "Hội nghị hợp nhất các tổ chức cộng sản thành lập Đảng Cộng sản Việt Nam diễn ra vào đầu năm 1930 ở đâu?",
        "dap_an_a": "Pác Bó (Cao Bằng)",
        "dap_an_b": "Cửu Long (Hương Cảng, Trung Quốc)",
        "dap_an_c": "Tân Trào (Tuyên Quang)",
        "dap_an_d": "Hà Nội",
        "dap_an_dung": "B",
        "giai_thich": "Nguyễn Ái Quốc chủ trì Hội nghị hợp nhất tại Cửu Long (Hồng Kông) đầu năm 1930.",
    },
    {
        "event_year": 1945,
        "keywords": ["Cách mạng Tháng Tám", "1945"],
        "cau_hoi": "Trong Cách mạng Tháng Tám 1945, Hà Nội giành chính quyền thắng lợi vào ngày nào?",
        "dap_an_a": "14/08/1945",
        "dap_an_b": "19/08/1945",
        "dap_an_c": "23/08/1945",
        "dap_an_d": "25/08/1945",
        "dap_an_dung": "B",
        "giai_thich": "Ngày 19/08/1945, cuộc mít tinh tại Nhà hát Lớn biến thành biểu tình vũ trang giành chính quyền ở Hà Nội.",
    },
    {
        "event_year": 1954,
        "keywords": ["Điện Biên Phủ", "Genève"],
        "cau_hoi": "Hiệp định quốc tế nào được ký kết ngày 21/07/1954 công nhận độc lập, chủ quyền và toàn vẹn lãnh thổ Việt Nam?",
        "dap_an_a": "Hiệp định Sơ bộ",
        "dap_an_b": "Hiệp định Genève (Giơ-ne-vơ)",
        "dap_an_c": "Hiệp định Paris",
        "dap_an_d": "Tạm ước 14/9",
        "dap_an_dung": "B",
        "giai_thich": "Sau chiến thắng Điện Biên Phủ, Hiệp định Genève 1954 buộc Pháp rút quân khỏi miền Bắc Việt Nam.",
    },
    {
        "event_year": 1972,
        "keywords": ["Điện Biên Phủ trên không", "1972"],
        "cau_hoi": "Chiến thắng 12 ngày đêm cuối tháng 12/1972 đập tan cuộc tập kích B-52 của Mỹ vào Hà Nội, Hải Phòng được gọi là gì?",
        "dap_an_a": "Chiến dịch Đường 9",
        "dap_an_b": "Chiến thắng Vạn Tường",
        "dap_an_c": "Điện Biên Phủ trên không",
        "dap_an_d": "Chiến dịch Tây Nguyên",
        "dap_an_dung": "C",
        "giai_thich": "Thắng lợi 12 ngày đêm tháng 12/1972 được mệnh danh là 'Điện Biên Phủ trên không', buộc Mỹ ký Hiệp định Paris 1973.",
    },
    {
        "event_year": 1975,
        "keywords": ["1975", "Giải phóng miền Nam"],
        "cau_hoi": "Chiến dịch cuối cùng giải phóng Sài Gòn - Gia Định tháng 4/1975 mang tên gì?",
        "dap_an_a": "Chiến dịch Tây Nguyên",
        "dap_an_b": "Chiến dịch Huế - Đà Nẵng",
        "dap_an_c": "Chiến dịch Hồ Chí Minh",
        "dap_an_d": "Chiến dịch Biên giới",
        "dap_an_dung": "C",
        "giai_thich": "Từ ngày 26/04 đến 30/04/1975, Chiến dịch Hồ Chí Minh toàn thắng giải phóng hoàn toàn miền Nam.",
    },
]


def _resolve_event_id(
    main_db: Session,
    event_year: Optional[int],
    keywords: Iterable[str],
    cache: Dict[Tuple[Optional[int], Tuple[str, ...]], Optional[int]],
    explicit_event_id: Optional[int] = None,
) -> Optional[int]:
    if explicit_event_id is not None:
        exists = main_db.query(SuKien.id).filter(SuKien.id == explicit_event_id).first()
        return exists[0] if exists else None

    kw_tuple = tuple(keywords)
    cache_key = (event_year, kw_tuple)
    if cache_key in cache:
        return cache[cache_key]

    matched_id: Optional[int] = None
    # Ưu tiên tìm khớp năm và từ khóa ranh giới từ trong tên sự kiện
    if event_year is not None:
        year_candidates = (
            main_db.query(SuKien.id, SuKien.ten_sukien)
            .filter(SuKien.nam_dien_ra == event_year)
            .order_by(SuKien.id.asc())
            .all()
        )
        for ev_id, title in year_candidates:
            lower_title = (title or "").lower()
            if any(re.search(rf"\b{re.escape(kw.lower())}\b", lower_title) for kw in kw_tuple):
                matched_id = ev_id
                break
        if matched_id is None and year_candidates:
            matched_id = year_candidates[0][0]

    # Dự phòng: chỉ khớp theo từ khóa có ranh giới từ và cùng khoảng thời gian (±25 năm nếu có event_year)
    if matched_id is None:
        for kw in kw_tuple:
            q = main_db.query(SuKien.id, SuKien.nam_dien_ra, SuKien.ten_sukien).filter(
                SuKien.ten_sukien.ilike(f"%{kw}%")
            )
            if event_year is not None:
                q = q.filter(
                    SuKien.nam_dien_ra >= event_year - 25,
                    SuKien.nam_dien_ra <= event_year + 25,
                )
            for ev_id, _, title in q.order_by(SuKien.id.asc()).all():
                if re.search(rf"\b{re.escape(kw.lower())}\b", (title or "").lower()):
                    matched_id = ev_id
                    break
            if matched_id is not None:
                break

    cache[cache_key] = matched_id
    return matched_id


def _load_batch_items() -> List[dict]:
    data_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    if not os.path.isdir(data_dir):
        return []
    batch_paths = sorted(
        set(
            glob.glob(os.path.join(data_dir, "batch*_event_quizzes.json"))
            + glob.glob(os.path.join(data_dir, "batch_id_*.json"))
        )
    )
    combined: List[dict] = []
    for batch_path in batch_paths:
        with open(batch_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            combined.extend(data)
    return combined


def _seed_question_table(
    main_db: Session,
    quiz_db: Session,
    model_cls,
    items: List[dict],
    require_event_id: bool,
    cache: Dict[Tuple[Optional[int], Tuple[str, ...]], Optional[int]],
) -> Tuple[int, int]:
    existing_texts = {row[0].strip() for row in quiz_db.query(model_cls.cau_hoi).all() if row[0]}
    inserted = 0
    skipped = 0

    for item in items:
        question_text = item["cau_hoi"].strip()
        if question_text in existing_texts:
            skipped += 1
            continue

        resolved_event_id = _resolve_event_id(
            main_db,
            item.get("event_year"),
            item.get("keywords", ()),
            cache,
            explicit_event_id=item.get("id_sukien"),
        )
        if require_event_id and resolved_event_id is None:
            skipped += 1
            continue

        quiz_db.add(
            model_cls(
                id_sukien=resolved_event_id,
                cau_hoi=question_text,
                dap_an_a=item["dap_an_a"],
                dap_an_b=item["dap_an_b"],
                dap_an_c=item["dap_an_c"],
                dap_an_d=item["dap_an_d"],
                dap_an_dung=item["dap_an_dung"],
                giai_thich=item.get("giai_thich"),
            )
        )
        existing_texts.add(question_text)
        inserted += 1

    return inserted, skipped


def seed_quiz_bank(main_db: Session, quiz_db: Session) -> dict:
    cache: Dict[Tuple[Optional[int], Tuple[str, ...]], Optional[int]] = {}
    all_event_quiz_items = list(SEED_EVENT_QUIZ_ITEMS) + _load_batch_items()
    quiz_ins, quiz_skip = _seed_question_table(
        main_db,
        quiz_db,
        CauHoiQuiz,
        all_event_quiz_items,
        require_event_id=True,
        cache=cache,
    )
    review_ins, review_skip = _seed_question_table(
        main_db,
        quiz_db,
        CauHoiOnTap,
        SEED_REVIEW_QUESTIONS,
        require_event_id=False,
        cache=cache,
    )
    quiz_db.commit()
    return {
        "quiz_inserted": quiz_ins,
        "quiz_skipped": quiz_skip,
        "review_inserted": review_ins,
        "review_skipped": review_skip,
    }


def main():
    Base.metadata.create_all(bind=quiz_engine, tables=TUNG_TABLES)
    MainSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    QuizSession = sessionmaker(autocommit=False, autoflush=False, bind=quiz_engine)

    with MainSession() as main_db, QuizSession() as quiz_db:
        try:
            stats = seed_quiz_bank(main_db, quiz_db)
            print(
                f"Seed Quiz hoàn tất: "
                f"+{stats['quiz_inserted']} cau_hoi_quiz (bỏ qua {stats['quiz_skipped']}), "
                f"+{stats['review_inserted']} cau_hoi_on_tap (bỏ qua {stats['review_skipped']})."
            )
        except Exception as exc:
            quiz_db.rollback()
            print(f"Lỗi khi seed Quiz: {exc}")
            raise


if __name__ == "__main__":
    main()

