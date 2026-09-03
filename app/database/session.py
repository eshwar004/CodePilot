from app.database.engine import engine
from sqlalchemy.orm import sessionmaker

SessionLocal = sessionmaker(bind=engine)