"""Knowledge Base für KI-Tools und Best Practices."""

import logging
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Column, DateTime, Integer, String, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from src.core.config import get_settings

logger = logging.getLogger(__name__)

Base = declarative_base()


def normalize_database_url(url: str) -> str:
    """Macht eine Datenbank-URL für SQLAlchemy nutzbar.

    Neon & Co. liefern ``postgresql://...``; SQLAlchemy braucht den Treiber
    explizit (``postgresql+psycopg://``). Für SQLite wird der Ordner angelegt.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    if url.startswith("sqlite:///"):
        db_path = url[len("sqlite:///"):]
        if db_path and db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    return url


class KnowledgeEntry(Base):
    """Ein Eintrag in der Wissensbasis."""

    __tablename__ = "knowledge"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False)
    category = Column(String(50), nullable=False)
    content = Column(Text, nullable=False)
    tags = Column(String(500), default="")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    def __repr__(self) -> str:
        return f"<KnowledgeEntry id={self.id} title={self.title!r}>"


class KnowledgeBase:
    """Verwaltet die interne Wissensbasis."""

    def __init__(self, database_url: str | None = None) -> None:
        settings = get_settings()
        url = normalize_database_url(database_url or settings.database_url)
        self.is_persistent = not url.startswith("sqlite")
        # pool_pre_ping: Serverless-Postgres (Neon) schläft ein – tote Verbindungen erneuern
        self.engine = create_engine(url, echo=False, pool_pre_ping=True)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        logger.info("KnowledgeBase initialisiert (%s)", "Postgres" if self.is_persistent else "SQLite")

    def add(
            self,
            title: str,
            category: str,
            content: str,
            tags: list[str] | None = None,
    ) -> int:
        with self.Session() as session:
            entry = KnowledgeEntry(
                title=title,
                category=category,
                content=content,
                tags=",".join(tags or []),
            )
            session.add(entry)
            session.commit()
            session.refresh(entry)
            return entry.id

    def search(
            self,
            query: str,
            category: str | None = None,
            limit: int = 20,
    ) -> list[KnowledgeEntry]:
        with self.Session() as session:
            q = session.query(KnowledgeEntry)
            if category:
                q = q.filter(KnowledgeEntry.category == category)
            like = f"%{query}%"
            q = q.filter(
                (KnowledgeEntry.title.ilike(like))
                | (KnowledgeEntry.content.ilike(like))
                | (KnowledgeEntry.tags.ilike(like))
            )
            return q.limit(limit).all()

    def list_by_category(self, category: str) -> list[KnowledgeEntry]:
        with self.Session() as session:
            return (
                session.query(KnowledgeEntry)
                .filter(KnowledgeEntry.category == category)
                .all()
            )

    def list_recent(self, category: str | None = None, limit: int = 20) -> list[KnowledgeEntry]:
        """Neueste Einträge zuerst."""
        with self.Session() as session:
            q = session.query(KnowledgeEntry)
            if category:
                q = q.filter(KnowledgeEntry.category == category)
            return q.order_by(KnowledgeEntry.id.desc()).limit(limit).all()

    def delete(self, entry_id: int) -> bool:
        """Löscht einen Eintrag. Gibt True zurück, wenn er existierte."""
        with self.Session() as session:
            entry = session.get(KnowledgeEntry, entry_id)
            if entry is None:
                return False
            session.delete(entry)
            session.commit()
            return True

    def count(self) -> int:
        with self.Session() as session:
            return session.query(KnowledgeEntry).count()