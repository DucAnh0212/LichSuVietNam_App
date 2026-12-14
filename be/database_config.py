import os
import uuid
from dotenv import load_dotenv
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    case,
    create_engine,
    func,
    text,
)
from sqlalchemy.orm import declarative_base, relationship

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _normalize_pg_url(url: str) -> str:
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg2://" + cleaned[len("postgres://"):]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg2://" + cleaned[len("postgresql://"):]
    return cleaned


DATABASE_URL = _normalize_pg_url(os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://admin:secretpassword@localhost:5433/lichsuvn_db",
))

QUIZ_DATABASE_URL = _normalize_pg_url(os.getenv(
    "QUIZ_DATABASE_URL",
    DATABASE_URL,
))

DB_POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "5"))
DB_MAX_OVERFLOW = int(os.getenv("DB_MAX_OVERFLOW", "5"))

engine = create_engine(
    DATABASE_URL,
    pool_size=DB_POOL_SIZE,
    max_overflow=DB_MAX_OVERFLOW,
    pool_timeout=30,
    pool_recycle=1800,
    pool_pre_ping=True,
)

# Engine riêng biệt cho Database Câu hỏi của Tùng (không làm thay đổi DB Đức Anh)
quiz_engine = create_engine(
    QUIZ_DATABASE_URL,
    pool_size=DB_POOL_SIZE,
    max_overflow=DB_MAX_OVERFLOW,
    pool_timeout=30,
    pool_recycle=1800,
    pool_pre_ping=True,
) if QUIZ_DATABASE_URL != DATABASE_URL else engine

Base = declarative_base()

# Khóa chính BIGINT trên PostgreSQL, tương thích autoincrement với SQLite khi chạy kiểm thử tự động
BIGINT_PK = BigInteger().with_variant(Integer, "sqlite")


class User(Base):
    __tablename__ = "users"

    id = Column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    ho_ten = Column(String(100), nullable=True)
    role = Column(String(20), default="USER")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Quan hệ với tiến trình đọc
    tien_trinh = relationship("TienTrinhDoc", back_populates="user", cascade="all, delete-orphan")


class TienTrinhDoc(Base):
    __tablename__ = "tien_trinh_doc"

    id = Column(BIGINT_PK, primary_key=True, autoincrement=True)
    id_user = Column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    id_sukien = Column(Integer, ForeignKey("su_kien.id", ondelete="CASCADE"), nullable=False, index=True)
    toa_do_scroll = Column(Integer, default=0)
    phan_tram_hoan_thanh = Column(Float, default=0.0)
    da_hoan_thanh = Column(Boolean, default=False)
    last_read_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("id_user", "id_sukien", name="uq_user_sukien"),
        Index("ix_tien_trinh_user_last_read", "id_user", "last_read_at"),
    )

    user = relationship("User", back_populates="tien_trinh")
    su_kien = relationship("SuKien")


class GiaiDoanLichSu(Base):
    __tablename__ = "giai_doan_lich_su"
    id = Column(Integer, primary_key=True, autoincrement=True)
    ten_giai_doan = Column(String(255), nullable=False)
    nam_bat_dau = Column(Integer, nullable=False)
    nam_ket_thuc = Column(Integer, nullable=False)
    loai_hinh = Column(String(50))
    mo_ta_ngan = Column(Text)


class SuKien(Base):
    __tablename__ = "su_kien"
    id = Column(Integer, primary_key=True, autoincrement=True)
    id_giai_doan = Column(Integer, ForeignKey("giai_doan_lich_su.id", ondelete="SET NULL"), nullable=True, index=True)

    ten_sukien = Column(String(255), nullable=False, index=True)
    nam_dien_ra = Column(Integer, nullable=False, index=True)
    thang_dien_ra = Column(Integer, nullable=True)
    ngay_dien_ra = Column(Integer, nullable=True)

    noi_dung_tom_tat = Column(Text)
    noi_dung_chi_tiet = Column(Text)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_su_kien_month_day", "thang_dien_ra", "ngay_dien_ra"),
        Index("ix_su_kien_timeline_sort", "nam_dien_ra", "thang_dien_ra", "ngay_dien_ra", "id"),
    )


class LienKetSuKien(Base):
    __tablename__ = "lien_ket_su_kien"
    id_sukien_goc = Column(Integer, ForeignKey("su_kien.id", ondelete="CASCADE"), primary_key=True)
    id_sukien_lien_quan = Column(Integer, ForeignKey("su_kien.id", ondelete="CASCADE"), primary_key=True)
    loai_lien_ket = Column(String(50), nullable=False)

    __table_args__ = (
        Index("ix_lien_ket_su_kien_target", "id_sukien_lien_quan"),
    )


class Media(Base):
    __tablename__ = "media"
    id = Column(Integer, primary_key=True, autoincrement=True)
    id_sukien = Column(Integer, ForeignKey("su_kien.id", ondelete="CASCADE"), nullable=False, index=True)
    loai_media = Column(String(50), nullable=False)  # 'IMAGE', 'YOUTUBE_VIDEO'
    url_link = Column(Text, nullable=False)
    nguon_goc = Column(String(255))
    tieu_de = Column(Text, nullable=True)
    is_thumbnail = Column(Boolean, default=False)

    __table_args__ = (
        Index("ix_media_sukien_thumb", "id_sukien", "is_thumbnail"),
    )


class CauHoiQuiz(Base):
    __tablename__ = "cau_hoi_quiz"
    id = Column(Integer, primary_key=True, autoincrement=True)
    id_sukien = Column(Integer, nullable=True, index=True)  # Không gắn ForeignKey vì su_kien nằm ở DB Đức Anh
    cau_hoi = Column(Text, nullable=False)
    dap_an_a = Column(Text, nullable=False)
    dap_an_b = Column(Text, nullable=False)
    dap_an_c = Column(Text, nullable=False)
    dap_an_d = Column(Text, nullable=False)
    dap_an_dung = Column(String(1), nullable=False)  # 'A', 'B', 'C', 'D'
    giai_thich = Column(Text, nullable=True)


class CauHoiOnTap(Base):
    __tablename__ = "cau_hoi_on_tap"
    id = Column(Integer, primary_key=True, autoincrement=True)
    id_sukien = Column(Integer, nullable=True, index=True)  # Không gắn ForeignKey vì su_kien nằm ở DB Đức Anh
    cau_hoi = Column(Text, nullable=False)
    dap_an_a = Column(Text, nullable=False)
    dap_an_b = Column(Text, nullable=False)
    dap_an_c = Column(Text, nullable=False)
    dap_an_d = Column(Text, nullable=False)
    dap_an_dung = Column(String(1), nullable=False)  # 'A', 'B', 'C', 'D'
    giai_thich = Column(Text, nullable=True)


class KetQuaQuiz(Base):
    __tablename__ = "ket_qua_quiz"
    id = Column(BIGINT_PK, primary_key=True, autoincrement=True)
    id_user = Column(Uuid(as_uuid=True), nullable=False, index=True)  # Tham chiếu users.id ở DB Đức Anh
    id_sukien = Column(Integer, nullable=True, index=True)  # NULL nếu là bài ôn tập tổng hợp
    loai_quiz = Column(String(30), nullable=False, default="EVENT_QUIZ")  # 'EVENT_QUIZ' | 'ON_TAP'
    diem_so = Column(Integer, nullable=False)
    tong_so_cau = Column(Integer, nullable=False)
    phan_tram_dung = Column(Float, nullable=False, default=0.0)
    danh_gia = Column(Text, nullable=True)
    completed_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    __table_args__ = (
        Index("ix_ket_qua_quiz_user_completed", "id_user", "completed_at"),
    )


class BinhLuan(Base):
    __tablename__ = "binh_luan"
    id = Column(BIGINT_PK, primary_key=True, autoincrement=True)
    id_sukien = Column(Integer, nullable=False, index=True)  # Tham chiếu su_kien.id ở DB Đức Anh
    id_user = Column(Uuid(as_uuid=True), nullable=False, index=True)  # Tham chiếu users.id ở DB Đức Anh
    parent_id = Column(
        BIGINT_PK,
        ForeignKey("binh_luan.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )  # NULL = bình luận gốc; != NULL = reply gom về bình luận gốc cấp 1
    reply_to_user_id = Column(Uuid(as_uuid=True), nullable=True)
    reply_to_name = Column(String(100), nullable=True)
    ten_hien_thi = Column(String(100), nullable=True)
    noi_dung = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_binh_luan_sukien_created", "id_sukien", "created_at"),
        Index("ix_binh_luan_parent_created", "parent_id", "created_at", "id"),
    )


class ThongBao(Base):
    __tablename__ = "thong_bao"
    id = Column(BIGINT_PK, primary_key=True, autoincrement=True)
    id_user_nhan = Column(Uuid(as_uuid=True), nullable=False, index=True)
    id_user_gui = Column(Uuid(as_uuid=True), nullable=False)
    ten_nguoi_gui = Column(String(100), nullable=False)
    loai = Column(String(30), nullable=False, default="COMMENT_REPLY")
    id_sukien = Column(Integer, nullable=False, index=True)
    id_binh_luan_goc = Column(
        BIGINT_PK,
        ForeignKey("binh_luan.id", ondelete="CASCADE"),
        nullable=True,
    )
    id_binh_luan_reply = Column(
        BIGINT_PK,
        ForeignKey("binh_luan.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    noi_dung_binh_luan = Column(Text, nullable=False)
    da_doc = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    __table_args__ = (
        Index("ix_thong_bao_user_created", "id_user_nhan", "created_at", "id"),
        Index("ix_thong_bao_user_unread", "id_user_nhan", "da_doc"),
    )


class TienTrinhQuiz(Base):
    __tablename__ = "tien_trinh_quiz"
    id = Column(BIGINT_PK, primary_key=True, autoincrement=True)
    id_user = Column(Uuid(as_uuid=True), nullable=False, index=True)
    loai_quiz = Column(String(30), nullable=False, default="EVENT_QUIZ")  # 'EVENT_QUIZ' | 'ON_TAP'
    scope_key = Column(String(100), nullable=False)
    id_sukien = Column(Integer, nullable=True, index=True)
    era_id = Column(Integer, nullable=True)
    current_index = Column(Integer, nullable=False, default=0)
    tong_so_cau = Column(Integer, nullable=False, default=0)
    question_ids_json = Column(Text, nullable=False, default="[]")
    answers_json = Column(Text, nullable=False, default="{}")
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("id_user", "loai_quiz", "scope_key", name="uq_tien_trinh_quiz_user_scope"),
        Index("ix_tien_trinh_quiz_user_updated", "id_user", "updated_at"),
    )


class DanhSachYeuThich(Base):
    __tablename__ = "danh_sach_yeu_thich"
    id = Column(BIGINT_PK, primary_key=True, autoincrement=True)
    id_user = Column(Uuid(as_uuid=True), nullable=False, index=True)  # Tham chiếu users.id ở DB Đức Anh
    id_sukien = Column(Integer, nullable=False, index=True)  # Tham chiếu su_kien.id ở DB Đức Anh
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    __table_args__ = (
        UniqueConstraint("id_user", "id_sukien", name="uq_yeu_thich_user_sukien"),
        Index("ix_yeu_thich_user_created", "id_user", "created_at"),
    )


def get_thumbnail_subquery(db):
    """Subquery dùng chung lấy 1 ảnh thumbnail đại diện (ưu tiên is_thumbnail=True, tự fallback sang IMAGE đầu tiên)."""
    preferred_thumb = func.min(case((Media.is_thumbnail == True, Media.url_link)))
    fallback_img = func.min(Media.url_link)
    return (
        db.query(
            Media.id_sukien,
            func.coalesce(preferred_thumb, fallback_img).label("thumbnail_url"),
        )
        .filter(Media.loai_media == "IMAGE")
        .group_by(Media.id_sukien)
        .subquery()
    )


CORE_TABLES = [
    User.__table__,
    TienTrinhDoc.__table__,
    GiaiDoanLichSu.__table__,
    SuKien.__table__,
    LienKetSuKien.__table__,
    Media.__table__,
]

TUNG_TABLES = [
    CauHoiQuiz.__table__,
    CauHoiOnTap.__table__,
    KetQuaQuiz.__table__,
    BinhLuan.__table__,
    ThongBao.__table__,
    TienTrinhQuiz.__table__,
    DanhSachYeuThich.__table__,
]

CORE_INDEX_SQL = [
    "CREATE INDEX IF NOT EXISTS ix_su_kien_id_giai_doan ON su_kien (id_giai_doan)",
    "CREATE INDEX IF NOT EXISTS ix_su_kien_month_day ON su_kien (thang_dien_ra, ngay_dien_ra)",
    "CREATE INDEX IF NOT EXISTS ix_su_kien_timeline_sort ON su_kien (nam_dien_ra, thang_dien_ra, ngay_dien_ra, id)",
    "CREATE INDEX IF NOT EXISTS ix_media_id_sukien ON media (id_sukien)",
    "CREATE INDEX IF NOT EXISTS ix_media_sukien_thumb ON media (id_sukien, is_thumbnail)",
    "CREATE INDEX IF NOT EXISTS ix_lien_ket_su_kien_target ON lien_ket_su_kien (id_sukien_lien_quan)",
    "CREATE INDEX IF NOT EXISTS ix_tien_trinh_user_last_read ON tien_trinh_doc (id_user, last_read_at)",
]

TUNG_MIGRATION_SQL = [
    "ALTER TABLE binh_luan ADD COLUMN IF NOT EXISTS parent_id BIGINT REFERENCES binh_luan(id) ON DELETE CASCADE",
    "ALTER TABLE binh_luan ADD COLUMN IF NOT EXISTS reply_to_user_id UUID",
    "ALTER TABLE binh_luan ADD COLUMN IF NOT EXISTS reply_to_name VARCHAR(100)",
]

TUNG_INDEX_SQL = [
    "CREATE INDEX IF NOT EXISTS ix_ket_qua_quiz_user_completed ON ket_qua_quiz (id_user, completed_at)",
    "CREATE INDEX IF NOT EXISTS ix_binh_luan_sukien_created ON binh_luan (id_sukien, created_at)",
    "CREATE INDEX IF NOT EXISTS ix_binh_luan_parent_created ON binh_luan (parent_id, created_at, id)",
    "CREATE INDEX IF NOT EXISTS ix_thong_bao_user_created ON thong_bao (id_user_nhan, created_at, id)",
    "CREATE INDEX IF NOT EXISTS ix_thong_bao_user_unread ON thong_bao (id_user_nhan, da_doc)",
    "CREATE INDEX IF NOT EXISTS ix_tien_trinh_quiz_user_updated ON tien_trinh_quiz (id_user, updated_at)",
    "CREATE INDEX IF NOT EXISTS ix_yeu_thich_user_created ON danh_sach_yeu_thich (id_user, created_at)",
]


def ensure_tung_schema(quiz_db_engine=quiz_engine) -> None:
    """Đảm bảo các bảng mới và cột reply bình luận tồn tại trên DB 2 (idempotent)."""
    Base.metadata.create_all(
        bind=quiz_db_engine,
        tables=[ThongBao.__table__, TienTrinhQuiz.__table__, DanhSachYeuThich.__table__],
        checkfirst=True,
    )
    with quiz_db_engine.begin() as conn:
        if quiz_db_engine.dialect.name == "postgresql":
            for ddl in TUNG_MIGRATION_SQL:
                conn.execute(text(ddl))
        for ddl in TUNG_INDEX_SQL:
            conn.execute(text(ddl))


def ensure_indexes(core_db_engine=engine, quiz_db_engine=quiz_engine) -> None:
    with core_db_engine.begin() as conn:
        for ddl in CORE_INDEX_SQL:
            conn.execute(text(ddl))
    with quiz_db_engine.begin() as conn:
        if quiz_db_engine.dialect.name == "postgresql":
            for ddl in TUNG_MIGRATION_SQL:
                conn.execute(text(ddl))
        for ddl in TUNG_INDEX_SQL:
            conn.execute(text(ddl))


if __name__ == "__main__":
    Base.metadata.create_all(bind=engine, tables=CORE_TABLES)
    Base.metadata.create_all(bind=quiz_engine, tables=TUNG_TABLES)
    ensure_indexes(engine, quiz_engine)
    print("Khởi tạo thành công các bảng và index Core + Quiz/Tiến độ/Bình luận!")
