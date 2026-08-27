# backend/app/models/ngo.py
import uuid
from datetime import datetime
from sqlalchemy import String, Text, ForeignKey, DateTime, LargeBinary
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from pgvector.sqlalchemy import Vector
from app.db import Base

class NgoCluster(Base):
    __tablename__ = "ngo_clusters"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cause_area: Mapped[str] = mapped_column(String, nullable=False)
    geography_bucket: Mapped[str] = mapped_column(String, nullable=False)

class NgoMatchingProfile(Base):
    __tablename__ = "ngo_matching_profile"
    ngo_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    auth_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False)
    mission_statement: Mapped[str] = mapped_column(Text, nullable=False)
    cause_area: Mapped[str] = mapped_column(String, nullable=False)
    geography_bucket: Mapped[str] = mapped_column(String, nullable=False)
    org_type: Mapped[str] = mapped_column(String, nullable=False)
    budget_range: Mapped[str] = mapped_column(String, nullable=False)
    org_size_bucket: Mapped[str] = mapped_column(String, nullable=False)
    past_grants: Mapped[str | None] = mapped_column(Text, nullable=True)
    website: Mapped[str | None] = mapped_column(Text, nullable=True)
    cluster_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("ngo_clusters.id"), nullable=True)
    profile_embedding: Mapped[list[float] | None] = mapped_column(Vector(384), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

class NgoIdentity(Base):
    __tablename__ = "ngo_identity"
    ngo_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("ngo_matching_profile.ngo_id"), primary_key=True)
    legal_name_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    ein_hash: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    address_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    contact_email_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    contact_phone_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    exact_budget_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
