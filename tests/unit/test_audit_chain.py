from __future__ import annotations

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.models.entities import AuditLog
from app.services.audit import verify_audit_chain, write_audit


def test_audit_hash_chain_detects_tampering():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        write_audit(db, "auth.login", "user", 1, 1, {"role": "ANALYST"})
        db.commit()
        write_audit(db, "media.uploaded", "media_file", 7, 1, {"media_type": "AUDIO", "size_bytes": 34})
        db.commit()
        write_audit(db, "analysis.requested", "analysis_job", "JOB-0001", 1, {"media_type": "AUDIO"})
        db.commit()

        result = verify_audit_chain(db)
        assert result == {"valid": True, "entries": 3, "first_invalid_id": None}

        first = db.query(AuditLog).order_by(AuditLog.id.asc()).first()
        second = db.query(AuditLog).order_by(AuditLog.id.asc()).offset(1).first()
        assert second.prev_hash == first.entry_hash

        # Direct SQL tamper simulates someone editing the table outside the app.
        db.execute(text("UPDATE audit_logs SET details = :details WHERE id = :id"), {"details": '{"media_type":"VIDEO"}', "id": second.id})
        db.commit()
        tampered = verify_audit_chain(db)
        assert tampered["valid"] is False
        assert tampered["first_invalid_id"] == second.id
    finally:
        db.close()
        engine.dispose()
