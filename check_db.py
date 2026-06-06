from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import os

DATABASE_URL = "postgresql://postgres:rishi@localhost:5432/vus_tracker"
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)

def check_variant(vid):
    db = SessionLocal()
    try:
        from database.models import Variant
        v = db.query(Variant).get(vid)
        if v:
            print(f"ID: {v.variant_id}")
            print(f"Gene: {v.gene}")
            print(f"Classification: '{v.current_classification}'")
        else:
            print("Variant not found")
    finally:
        db.close()

if __name__ == "__main__":
    check_variant(5)
