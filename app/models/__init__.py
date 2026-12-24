"""Database models for NEUROSCAN."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


ROLE_ADMIN = "admin"
ROLE_RESEARCHER = "researcher"
ROLE_REVIEWER = "reviewer"
VALID_ROLES = (ROLE_ADMIN, ROLE_RESEARCHER, ROLE_REVIEWER)

TEST_TYPES = ("ABR", "OAE")
EARS = ("LEFT", "RIGHT")
SESSION_STATUSES = ("CREATED", "ACTIVE", "PAUSED", "COMPLETED", "CANCELLED")
INTERPRETATION_STATUSES = ("PENDING_REVIEW", "UNCLASSIFIED", "INCONCLUSIVE", "PASS", "REFER", "NOT_PERFORMED")
REPORT_REVIEW_STATUSES = ("PENDING_REVIEW", "APPROVED", "REJECTED")


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False, default="")
    email = db.Column(db.String(120), nullable=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(24), nullable=False, default=ROLE_RESEARCHER, index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    must_change_password = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_login = db.Column(db.DateTime, nullable=True)

    sessions = db.relationship("ScreeningSession", back_populates="operator", lazy="dynamic")
    audit_logs = db.relationship("AuditLog", back_populates="user", lazy="dynamic")

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password, method="scrypt")

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def has_role(self, *roles: str) -> bool:
        return self.role in roles

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "full_name": self.full_name or self.username,
            "email": self.email or "",
            "role": self.role,
            "is_active": self.is_active,
            "must_change_password": self.must_change_password,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "last_login": self.last_login.isoformat() if self.last_login else None,
        }


class Patient(db.Model):
    __tablename__ = "patients"

    id = db.Column(db.Integer, primary_key=True)
    patient_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    patient_name = db.Column(db.String(120), nullable=False, index=True)
    date_of_birth = db.Column(db.Date, nullable=False)
    gender = db.Column(db.String(20), nullable=True)
    centre_id = db.Column(db.String(40), nullable=False, default="NS-LAB-01", index=True)
    guardian_contact = db.Column(db.String(120), nullable=True)
    medical_notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    archived_at = db.Column(db.DateTime, nullable=True, index=True)

    sessions = db.relationship(
        "ScreeningSession",
        back_populates="patient",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )
    reports = db.relationship(
        "Report",
        back_populates="patient",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    @property
    def age_days(self) -> int:
        if not self.date_of_birth:
            return 0
        delta = date.today() - self.date_of_birth
        return max(0, delta.days)

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None

    def to_dict(self, include_sensitive: bool = False, include_counts: bool = False) -> dict:
        data = {
            "id": self.id,
            "patient_code": self.patient_code,
            "patient_name": self.patient_name,
            "date_of_birth": self.date_of_birth.isoformat() if self.date_of_birth else None,
            "age_days": self.age_days,
            "gender": self.gender or "",
            "centre_id": self.centre_id,
            "medical_notes": self.medical_notes or "",
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "archived_at": self.archived_at.isoformat() if self.archived_at else None,
            "is_archived": self.is_archived,
        }
        if include_sensitive:
            data["guardian_contact"] = self.guardian_contact or ""
        else:
            data["guardian_contact"] = "*** Restricted ***" if self.guardian_contact else ""
        if include_counts:
            abr_count = self.sessions.filter_by(test_type="ABR").count()
            oae_count = self.sessions.filter_by(test_type="OAE").count()
            latest = self.sessions.order_by(ScreeningSession.created_at.desc()).first()
            data["abr_sessions"] = abr_count
            data["oae_sessions"] = oae_count
            data["latest_session"] = latest.session_code if latest else None
            data["latest_session_date"] = latest.created_at.isoformat() if latest and latest.created_at else None
        return data


class ScreeningSession(db.Model):
    __tablename__ = "screening_sessions"

    id = db.Column(db.Integer, primary_key=True)
    session_code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    operator_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    test_type = db.Column(db.String(10), nullable=False, index=True)  # ABR or OAE
    ear = db.Column(db.String(10), nullable=False, index=True)  # LEFT or RIGHT
    start_time = db.Column(db.DateTime, nullable=True)
    end_time = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), nullable=False, default="CREATED", index=True)
    device_id = db.Column(db.String(64), nullable=False, default="STM32_NUCLEO_F446RE")
    technical_notes = db.Column(db.Text, nullable=True)
    is_simulated = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    patient = db.relationship("Patient", back_populates="sessions")
    operator = db.relationship("User", back_populates="sessions")
    abr_result = db.relationship(
        "ABRResult", back_populates="session", uselist=False, cascade="all, delete-orphan"
    )
    oae_result = db.relationship(
        "OAEResult", back_populates="session", uselist=False, cascade="all, delete-orphan"
    )
    waveforms = db.relationship(
        "WaveformMetadata",
        back_populates="session",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )
    annotations = db.relationship(
        "WaveAnnotation",
        back_populates="session",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )
    reports = db.relationship("Report", back_populates="session", lazy="dynamic")

    def to_dict(self, include_details: bool = False) -> dict:
        data = {
            "id": self.id,
            "session_code": self.session_code,
            "patient_id": self.patient_id,
            "patient_code": self.patient.patient_code if self.patient else None,
            "patient_name": self.patient.patient_name if self.patient else None,
            "operator_id": self.operator_id,
            "operator_name": (self.operator.full_name or self.operator.username) if self.operator else "System",
            "test_type": self.test_type,
            "ear": self.ear,
            "start_time": self.start_time.isoformat() if self.start_time else None,
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "status": self.status,
            "device_id": self.device_id,
            "technical_notes": self.technical_notes or "",
            "is_simulated": self.is_simulated,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "waveform_count": self.waveforms.count(),
        }
        if include_details:
            data["abr_result"] = self.abr_result.to_dict() if self.abr_result else None
            data["oae_result"] = self.oae_result.to_dict() if self.oae_result else None
            data["annotations"] = [a.to_dict() for a in self.annotations.order_by(WaveAnnotation.wave_label).all()]
            data["waveforms"] = [w.to_dict() for w in self.waveforms.order_by(WaveformMetadata.created_at.desc()).all()]
        return data


class ABRResult(db.Model):
    __tablename__ = "abr_results"

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(
        db.Integer,
        db.ForeignKey("screening_sessions.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    stimulus_type = db.Column(db.String(40), nullable=False, default="CLICK")
    stimulus_intensity = db.Column(db.Float, nullable=True)
    stimulus_unit = db.Column(db.String(16), nullable=False, default="dB nHL")
    repetition_rate = db.Column(db.Float, nullable=True)
    sample_rate = db.Column(db.Float, nullable=True)
    response_count = db.Column(db.Integer, nullable=False, default=0)
    averaging_count = db.Column(db.Integer, nullable=False, default=0)
    test_duration_s = db.Column(db.Float, nullable=True)
    noise_level = db.Column(db.Float, nullable=True)
    snr = db.Column(db.Float, nullable=True)
    signal_quality = db.Column(db.String(32), nullable=False, default="NO_DATA")
    interpretation_status = db.Column(db.String(32), nullable=False, default="PENDING_REVIEW")
    reviewer_notes = db.Column(db.Text, nullable=True)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    session = db.relationship("ScreeningSession", back_populates="abr_result")
    reviewer = db.relationship("User", foreign_keys=[reviewed_by])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "session_id": self.session_id,
            "stimulus_type": self.stimulus_type,
            "stimulus_intensity": self.stimulus_intensity,
            "stimulus_unit": self.stimulus_unit,
            "repetition_rate": self.repetition_rate,
            "sample_rate": self.sample_rate,
            "response_count": self.response_count,
            "averaging_count": self.averaging_count,
            "test_duration_s": self.test_duration_s,
            "noise_level": self.noise_level,
            "snr": self.snr,
            "signal_quality": self.signal_quality,
            "interpretation_status": self.interpretation_status,
            "reviewer_notes": self.reviewer_notes or "",
            "reviewed_by": self.reviewer.username if self.reviewer else None,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
        }


class WaveAnnotation(db.Model):
    __tablename__ = "wave_annotations"

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(
        db.Integer, db.ForeignKey("screening_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    wave_label = db.Column(db.String(10), nullable=False)  # I, III, V
    latency_ms = db.Column(db.Float, nullable=False)
    amplitude_uv = db.Column(db.Float, nullable=False)
    notes = db.Column(db.Text, nullable=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    annotated_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    session = db.relationship("ScreeningSession", back_populates="annotations")
    reviewer = db.relationship("User")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "session_id": self.session_id,
            "wave_label": self.wave_label,
            "latency_ms": self.latency_ms,
            "amplitude_uv": self.amplitude_uv,
            "notes": self.notes or "",
            "reviewer": (self.reviewer.full_name or self.reviewer.username) if self.reviewer else "Unknown",
            "annotated_at": self.annotated_at.isoformat() if self.annotated_at else None,
        }


class OAEResult(db.Model):
    __tablename__ = "oae_results"

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(
        db.Integer,
        db.ForeignKey("screening_sessions.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    stimulus_type = db.Column(db.String(40), nullable=False, default="DPOAE")
    stimulus_frequency = db.Column(db.String(120), nullable=True)  # e.g. "1000,2000,3000,4000"
    stimulus_intensity = db.Column(db.Float, nullable=True)
    test_duration_s = db.Column(db.Float, nullable=True)
    microphone_status = db.Column(db.String(32), nullable=False, default="UNVERIFIED")
    microphone_response = db.Column(db.Float, nullable=True)
    noise_floor = db.Column(db.Float, nullable=True)
    snr = db.Column(db.Float, nullable=True)
    response_type = db.Column(db.String(32), nullable=False, default="MICROPHONE_SIGNAL")
    calibrated = db.Column(db.Boolean, nullable=False, default=False)
    signal_quality = db.Column(db.String(32), nullable=False, default="NO_DATA")
    interpretation_status = db.Column(db.String(32), nullable=False, default="PENDING_REVIEW")
    frequency_bins_json = db.Column(db.Text, nullable=True)
    reviewer_notes = db.Column(db.Text, nullable=True)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    session = db.relationship("ScreeningSession", back_populates="oae_result")
    reviewer = db.relationship("User", foreign_keys=[reviewed_by])

    def to_dict(self) -> dict:
        bins = []
        if self.frequency_bins_json:
            try:
                bins = json.loads(self.frequency_bins_json)
            except (ValueError, TypeError):
                bins = []
        return {
            "id": self.id,
            "session_id": self.session_id,
            "stimulus_type": self.stimulus_type,
            "stimulus_frequency": self.stimulus_frequency or "",
            "stimulus_intensity": self.stimulus_intensity,
            "test_duration_s": self.test_duration_s,
            "microphone_status": self.microphone_status,
            "microphone_response": self.microphone_response,
            "noise_floor": self.noise_floor,
            "snr": self.snr,
            "response_type": self.response_type,
            "calibrated": self.calibrated,
            "signal_quality": self.signal_quality,
            "interpretation_status": self.interpretation_status,
            "frequency_bins": bins,
            "reviewer_notes": self.reviewer_notes or "",
            "reviewed_by": self.reviewer.username if self.reviewer else None,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
        }


class WaveformMetadata(db.Model):
    __tablename__ = "waveform_metadata"

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(
        db.Integer, db.ForeignKey("screening_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_waveform_id = db.Column(
        db.Integer, db.ForeignKey("waveform_metadata.id", ondelete="SET NULL"), nullable=True
    )
    waveform_type = db.Column(db.String(32), nullable=False, index=True)
    file_path = db.Column(db.String(256), nullable=False)
    sample_rate = db.Column(db.Float, nullable=False, default=1000.0)
    sample_count = db.Column(db.Integer, nullable=False, default=0)
    amplitude_unit = db.Column(db.String(20), nullable=False, default="uV")
    checksum = db.Column(db.String(64), nullable=False)
    processing_parameters = db.Column(db.Text, nullable=True)
    is_simulated = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    session = db.relationship("ScreeningSession", back_populates="waveforms")

    def to_dict(self) -> dict:
        params = {}
        if self.processing_parameters:
            try:
                params = json.loads(self.processing_parameters)
            except (ValueError, TypeError):
                params = {"raw": self.processing_parameters}
        return {
            "id": self.id,
            "session_id": self.session_id,
            "session_code": self.session.session_code if self.session else None,
            "patient_code": self.session.patient.patient_code if self.session and self.session.patient else None,
            "test_type": self.session.test_type if self.session else None,
            "ear": self.session.ear if self.session else None,
            "parent_waveform_id": self.parent_waveform_id,
            "waveform_type": self.waveform_type,
            "file_path": self.file_path,
            "sample_rate": self.sample_rate,
            "sample_count": self.sample_count,
            "amplitude_unit": self.amplitude_unit,
            "checksum": self.checksum,
            "processing_parameters": params,
            "is_simulated": self.is_simulated,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Report(db.Model):
    __tablename__ = "reports"

    id = db.Column(db.Integer, primary_key=True)
    report_code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    session_id = db.Column(db.Integer, db.ForeignKey("screening_sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    generated_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    file_path = db.Column(db.String(256), nullable=False)
    checksum = db.Column(db.String(64), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    review_status = db.Column(db.String(24), nullable=False, default="PENDING_REVIEW", index=True)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    review_comments = db.Column(db.Text, nullable=True)

    patient = db.relationship("Patient", back_populates="reports")
    session = db.relationship("ScreeningSession", back_populates="reports")
    generator = db.relationship("User", foreign_keys=[generated_by])
    reviewer = db.relationship("User", foreign_keys=[reviewed_by])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "report_code": self.report_code,
            "patient_id": self.patient_id,
            "patient_code": self.patient.patient_code if self.patient else None,
            "patient_name": self.patient.patient_name if self.patient else None,
            "session_id": self.session_id,
            "session_code": self.session.session_code if self.session else None,
            "test_type": self.session.test_type if self.session else "COMBINED",
            "generated_by": (self.generator.full_name or self.generator.username) if self.generator else "System",
            "file_path": self.file_path,
            "checksum": self.checksum,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "review_status": self.review_status,
            "reviewed_by": (self.reviewer.full_name or self.reviewer.username) if self.reviewer else None,
            "reviewed_at": self.reviewed_at.isoformat() if self.reviewed_at else None,
            "review_comments": self.review_comments or "",
        }


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    username_snapshot = db.Column(db.String(64), nullable=False, default="anonymous")
    action = db.Column(db.String(64), nullable=False, index=True)
    entity_type = db.Column(db.String(40), nullable=False, index=True)
    entity_id = db.Column(db.String(64), nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    timestamp = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    details = db.Column(db.Text, nullable=True)

    user = db.relationship("User", back_populates="audit_logs")

    def to_dict(self) -> dict:
        details_obj = self.details or ""
        try:
            details_obj = json.loads(self.details) if self.details else {}
        except (ValueError, TypeError):
            pass
        return {
            "id": self.id,
            "user_id": self.user_id,
            "username": self.username_snapshot,
            "action": self.action,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id or "",
            "ip_address": self.ip_address or "",
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "details": details_obj,
        }


class SystemSetting(db.Model):
    __tablename__ = "system_settings"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(64), unique=True, nullable=False, index=True)
    value = db.Column(db.Text, nullable=False, default="")
    category = db.Column(db.String(32), nullable=False, default="application", index=True)
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "value": self.value,
            "category": self.category,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


CALIBRATION_STATUSES = ("NOT_CALIBRATED", "CALIBRATION_REQUIRED", "CALIBRATED", "CALIBRATION_EXPIRED")


class CalibrationRecord(db.Model):
    """Instrument-measured calibration metadata for ABR and OAE acquisition chains.

    Never populated with fake default measurements — null values mean NOT MEASURED.
    """

    __tablename__ = "calibration_records"

    id = db.Column(db.Integer, primary_key=True)
    modality = db.Column(db.String(10), unique=True, nullable=False, index=True)  # ABR or OAE
    status = db.Column(db.String(32), nullable=False, default="NOT_CALIBRATED")
    adc_ref_voltage_v = db.Column(db.Float, nullable=True)
    adc_resolution_bits = db.Column(db.Integer, nullable=True)
    afe_gain = db.Column(db.Float, nullable=True)
    offset_correction = db.Column(db.Float, nullable=True)
    verified_sample_rate_hz = db.Column(db.Float, nullable=True)
    timing_error_pct = db.Column(db.Float, nullable=True)
    mic_sensitivity_mv_pa = db.Column(db.Float, nullable=True)
    reference_spl_db = db.Column(db.Float, nullable=True)
    frequency_response_notes = db.Column(db.Text, nullable=True)
    instrument_id = db.Column(db.String(120), nullable=True)
    calibrated_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    calibrated_at = db.Column(db.DateTime, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    calibrator = db.relationship("User", foreign_keys=[calibrated_by])

    def effective_status(self) -> str:
        if self.status == "CALIBRATED" and self.expires_at and self.expires_at < utcnow():
            return "CALIBRATION_EXPIRED"
        return self.status

    def is_valid_calibrated(self) -> bool:
        return self.effective_status() == "CALIBRATED"

    def to_dict(self) -> dict:
        eff = self.effective_status()
        return {
            "id": self.id,
            "modality": self.modality,
            "status": eff,
            "is_valid": eff == "CALIBRATED",
            "adc_ref_voltage_v": self.adc_ref_voltage_v,
            "adc_resolution_bits": self.adc_resolution_bits,
            "afe_gain": self.afe_gain,
            "offset_correction": self.offset_correction,
            "verified_sample_rate_hz": self.verified_sample_rate_hz,
            "timing_error_pct": self.timing_error_pct,
            "mic_sensitivity_mv_pa": self.mic_sensitivity_mv_pa,
            "reference_spl_db": self.reference_spl_db,
            "frequency_response_notes": self.frequency_response_notes or "",
            "instrument_id": self.instrument_id or "",
            "calibrated_by": self.calibrator.username if self.calibrator else None,
            "calibrated_at": self.calibrated_at.isoformat() if self.calibrated_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "notes": self.notes or "",
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

