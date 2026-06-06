from sqlalchemy import create_engine
from database.models import Base

# -----------------------------
# DATABASE CONNECTION
# -----------------------------
DATABASE_URL = "postgresql://postgres:rishi@localhost:5432/vus_tracker"

engine = create_engine(DATABASE_URL)

def init_db():
    print("📦 Creating database tables...")
    Base.metadata.create_all(bind=engine)
    print("✅ All tables created successfully")

if __name__ == "__main__":
    init_db()
