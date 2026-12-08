import os
import random
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)

from faker import Faker
from sqlalchemy.orm import sessionmaker

from auth_utils import hash_password
from database_config import SuKien, TienTrinhDoc, User, engine

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, expire_on_commit=False)
fake = Faker("vi_VN")

TARGET_EVENT_IDS = [
    2, 3, 4, 5, 7, 9, 10, 11, 12, 13, 14, 15, 17,
    18, 19, 21, 22, 23, 26, 27, 28, 30, 336, 844, 891, 933,
]


def seed_users_and_progress(num_random_users: int = 100):
    db = SessionLocal()
    try:
        # Ưu tiên danh sách sự kiện mục tiêu; nếu DB mới có ID khác thì lấy động tối đa 30 sự kiện đầu tiên
        valid_event_ids = [
            r[0] for r in db.query(SuKien.id).filter(SuKien.id.in_(TARGET_EVENT_IDS)).all()
        ]
        if not valid_event_ids:
            valid_event_ids = [
                r[0] for r in db.query(SuKien.id).order_by(SuKien.id.asc()).limit(30).all()
            ]
        if not valid_event_ids:
            print(" Không tìm thấy sự kiện nào trong cơ sở dữ liệu!")
            return

        print(f" Nhận diện {len(valid_event_ids)} sự kiện mục tiêu để tạo tiến trình đọc.")

        # 1. Tạo 1 tài khoản Test cố định (idempotent)
        test_username = "admin_test"
        existing_test = db.query(User).filter(User.username == test_username).first()
        if not existing_test:
            test_user = User(
                username=test_username,
                email="admin_test@lichsuvn.edu.vn",
                password_hash=hash_password("Test123456"),
                ho_ten="Quản Trị Viên Test",
                role="ADMIN",
            )
            db.add(test_user)
            db.flush()
            created_users = [test_user]
        else:
            created_users = [existing_test]

        # 2. Tạo tài khoản mẫu ngẫu nhiên bằng Faker (tránh trùng username/email)
        print(f" Đang sinh {num_random_users} tài khoản người dùng mẫu...")
        existing_usernames = {r[0].lower() for r in db.query(User.username).all()}
        for _ in range(num_random_users):
            uname = f"{fake.user_name()}_{random.randint(1000, 9999)}"
            while uname.lower() in existing_usernames:
                uname = f"{fake.user_name()}_{random.randint(1000, 9999)}"
            existing_usernames.add(uname.lower())
            email = f"{uname}@{fake.free_email_domain()}"
            random_pwd = fake.password(length=10)

            user = User(
                username=uname,
                email=email,
                password_hash=hash_password(random_pwd),
                ho_ten=fake.name(),
                role="USER",
            )
            db.add(user)
            created_users.append(user)

        db.flush()
        print(f" Đã chuẩn bị tổng cộng {len(created_users)} người dùng.")

        # 3. Tạo tiến trình đọc đúng thang đo 0.0..100.0 và bỏ qua cặp (user, event) đã tồn tại
        print(" Đang sinh dữ liệu tiến trình đọc mẫu...")
        user_ids = [u.id for u in created_users]
        existing_pairs = {
            (r.id_user, r.id_sukien)
            for r in db.query(TienTrinhDoc.id_user, TienTrinhDoc.id_sukien)
            .filter(TienTrinhDoc.id_user.in_(user_ids))
            .all()
        }

        progress_records = []
        for u in created_users:
            num_events_read = random.randint(1, min(5, len(valid_event_ids)))
            selected_events = random.sample(valid_event_ids, num_events_read)

            for ev_id in selected_events:
                if (u.id, ev_id) in existing_pairs:
                    continue
                existing_pairs.add((u.id, ev_id))
                is_completed = random.choice([True, False, False])

                if is_completed:
                    scroll_pos = random.randint(3000, 5000)
                    pct = 100.0
                else:
                    scroll_pos = random.randint(200, 2500)
                    pct = round(random.uniform(10.0, 85.0), 2)

                progress = TienTrinhDoc(
                    id_user=u.id,
                    id_sukien=ev_id,
                    toa_do_scroll=scroll_pos,
                    phan_tram_hoan_thanh=pct,
                    da_hoan_thanh=is_completed,
                    last_read_at=fake.date_time_between(start_date="-30d", end_date="now"),
                )
                progress_records.append(progress)

        if progress_records:
            db.bulk_save_objects(progress_records)
        db.commit()
        print(f"HOÀN TẤT! Đã thêm {len(progress_records)} bản ghi tiến trình đọc mới.")
        print("Tài khoản test dùng để kiểm tra API: Username: 'admin_test' | Mật khẩu: 'Test123456'")

    except Exception as e:
        db.rollback()
        print(f"Lỗi khi sinh dữ liệu: {e}")
    finally:
        db.close()


if __name__ == "__main__":
    seed_users_and_progress()
