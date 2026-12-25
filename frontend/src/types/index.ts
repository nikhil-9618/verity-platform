export type Role = 'ADMIN' | 'ANALYST' | 'VIEWER';
export type Classification = 'GENUINE' | 'SUSPICIOUS' | 'INCONCLUSIVE' | 'ERROR' | 'NOT_AVAILABLE';

export interface AuthUser {
  id: number;
  email: string;
  login_code: string | null;
  full_name: string | null;
  role: Role;
  is_active: boolean;
  email_verified: boolean;
  email_verified_at: string | null;
  created_at: string;
}

export interface AuthResponse {
  access_token?: string;
  token_type?: string;
  expires_in?: number;
  user: AuthUser;
  verification_required: boolean;
  email_verified: boolean;
}

export interface EmailDeliveryStatus {
  status: 'SENT' | 'FAILED' | 'NOT_DELIVERED' | 'SKIPPED' | string;
  provider: string;
  delivered: boolean;
  recipient_masked: string;
  attempts: number;
}

export interface RegisterResponse {
  user: AuthUser;
  verification_required: boolean;
  email_verified: boolean;
  email_delivery?: EmailDeliveryStatus;
  message: string;
  // Present only when the deployment disables email verification.
  access_token?: string;
  token_type?: string;
  expires_in?: number;
}

export interface MediaFile {
  id: number;
  media_type: 'AUDIO' | 'VIDEO';
  original_filename: string;
  content_type: string;
  extension: string;
  size_bytes: number;
  sha256: string;
  duration_seconds: number | null;
  sample_rate: number | null;
  channels: number | null;
  width: number | null;
  height: number | null;
  fps: number | null;
  frame_count: number | null;
  created_at: string;
  expires_at: string | null;
  content_url?: string;
  content_url_expires_in_seconds?: number;
}

export interface EvidenceItem {
  id: number;
  job_id: string | null;
  media_type: 'AUDIO' | 'VIDEO';
  type: string;
  label: string | null;
  start_seconds: number | null;
  end_seconds: number | null;
  frame_index: number | null;
  score: number | null;
  description: string | null;
  metadata: Record<string, any>;
  has_artifact: boolean;
  artifact_url: string | null;
  created_at: string;
}

export interface SuspiciousWindow {
  start_seconds: number;
  end_seconds: number;
}

export interface SuspiciousFrame {
  timestamp_seconds: number;
  frame_index: number;
  score: number | null;
}

export interface SegmentResult {
  index?: number;
  start_seconds: number;
  end_seconds: number;
  score: number | null;
  classification: Classification;
  [key: string]: any;
}

export interface AudioResult {
  job_id: string;
  analysis_id: number;
  media_type: 'audio';
  status: string;
  media: MediaFile | null;
  report_id: string | null;
  classification: Classification;
  score: number | null;
  reason: string | null;
  score_interpretation: string | null;
  score_is_calibrated_probability: boolean;
  threshold_low: number;
  threshold_high: number;
  aggregation: string | null;
  model_version: string | null;
  architecture: string | null;
  model_status: string | null;
  dataset: string | null;
  dataset_kind: string | null;
  processing_ms: number | null;
  duration_seconds: number | null;
  sample_rate: number | null;
  original_sample_rate: number | null;
  original_channels: number | null;
  decoder: string | null;
  window_seconds: number | null;
  hop_seconds: number | null;
  segments: SegmentResult[];
  suspicious_timestamps: SuspiciousWindow[];
  waveform: { buckets?: Array<{ t: number; min: number; max: number }>; duration?: number; sample_rate?: number; [key: string]: any };
  spectrogram: { values?: number[][]; mel_bins?: number; time_bins?: number; duration_seconds?: number; db_min?: number; db_max?: number; scale?: string; note?: string; [key: string]: any };
  features: Record<string, any>;
  flags: string[];
  limitations: string[];
  evidence: EvidenceItem[];
}

export interface VideoResult {
  job_id: string;
  analysis_id: number;
  media_type: 'video';
  status: string;
  media: MediaFile | null;
  report_id: string | null;
  classification: Classification;
  score: number | null;
  reason: string | null;
  score_interpretation: string | null;
  score_is_calibrated_probability: boolean;
  threshold_low: number;
  threshold_high: number;
  aggregation: string | null;
  model_version: string | null;
  architecture: string | null;
  model_status: string | null;
  dataset: string | null;
  dataset_kind: string | null;
  processing_ms: number | null;
  video: Record<string, any>;
  timeline: Array<Record<string, any>>;
  health_timeline?: Array<Record<string, any>>;
  frame_classifications: Array<Record<string, any>>;
  suspicious_frames: Array<Record<string, any>>;
  suspicious_timestamps: SuspiciousFrame[];
  temporal_consistency: Record<string, any>;
  flags: string[];
  limitations: string[];
  evidence: EvidenceItem[];
}

export interface JobSummary {
  id: number;
  job_id: string;
  media_id: number;
  media_type: 'AUDIO' | 'VIDEO';
  status: string;
  original_filename: string | null;
  classification: Classification | null;
  score: number | null;
  error_message: string | null;
  queued_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  processing_ms: number | null;
  created_at: string;
  report_id: string | null;
}

export interface AnalysisJobDetail extends JobSummary {
  media: MediaFile | null;
  audio_result: AudioResult | null;
  video_result: VideoResult | null;
  limitations: string;
}

export interface AnalysisSummary {
  total_analyses: number;
  by_media_type: Record<string, number>;
  by_status: Record<string, number>;
  audio_classifications: Record<string, number>;
  video_classifications: Record<string, number>;
  suspicious_findings: { audio: number; video: number; note: string };
  processing: { average_ms: number | null; completed_with_timing: number };
  recent: JobSummary[];
  defaults: { audio_model: string; video_model: string };
}

export interface TrustedIdentity {
  id: number;
  kind: 'TRUSTED_CONTACT' | 'REGISTERED_IDENTITY';
  label: string;
  identifier: string;
  is_active: boolean;
  has_enrollment_secret: boolean;
  created_at: string;
}

export interface IndicatorDetail {
  code: string;
  title: string;
  severity: 'high' | 'medium' | 'low' | string;
  explanation: string;
  matched_terms: string[];
  rule_based: boolean;
}

export interface MediaFinding {
  classification: string;
  score: number | null;
  score_is_calibrated_probability?: boolean;
  job_id: string | null;
  status: string | null;
  model_status: string | null;
  model_version?: string | null;
  architecture?: string | null;
}

export interface VerificationSessionDetail {
  id: number;
  session_id: string;
  status: string;
  identity_status: string;
  claimed_identity: string;
  channel: string;
  request_text: string;
  verification_method: string;
  verification_method_label: string;
  trusted_identity: TrustedIdentity | null;
  media_findings: { audio: MediaFinding; video: MediaFinding };
  request_indicators: string[];
  indicator_details: IndicatorDetail[];
  recommended_action: string[];
  challenge: {
    delivery: 'MANUAL' | 'EMAIL';
    delivery_status: string | null;
    delivered_to: string | null;
    delivered_at: string | null;
    expires_at: string;
    manual_delivery: boolean;
    instruction: string;
    proves_identity: boolean;
    code?: string;
    code_notice?: string;
    delivery_result?: EmailDeliveryStatus;
  } | null;
  callback: { reference: string; registered_identifier_masked: string | null; contact_label: string | null; instruction: string } | null;
  registered_identity_step: { registered_identity: string | null; registered_identifier_masked: string | null; instruction: string } | null;
  verification_result: { verified_at: string | null; note: string | null; failed_attempts: number; max_attempts: number };
  expires_at: string | null;
  created_at: string;
  updated_at: string;
  events: Array<{ id: number; event_type: string; outcome: string | null; detail: string | null; actor_id: number | null; created_at: string }>;
  report_id: string | null;
  limitations: string[];
  note: string;
}

export interface VerificationSessionSummary {
  id: number;
  session_id: string;
  claimed_identity: string;
  channel: string;
  verification_method: string;
  status: string;
  request_indicators: string[];
  created_at: string;
  expires_at: string | null;
  verified_at: string | null;
  report_id: string | null;
}

export interface MetricsBlock {
  samples: number;
  threshold: number;
  accuracy: number;
  precision: number;
  recall: number;
  f1: number;
  far: number;
  frr: number;
  confusion_matrix: { tn: number; fp: number; fn: number; tp: number };
  roc_auc: number;
  average_precision: number;
  eer: number;
  eer_threshold: number;
  roc: { fpr: number[]; tpr: number[]; thresholds: Array<number | null> };
}

export interface ModelEntry {
  architecture: string;
  status: string;
  model_version?: string;
  weights_present?: boolean;
  metadata_present?: boolean;
  is_default?: boolean;
  dataset?: string;
  dataset_kind?: string;
  input?: Record<string, any>;
  threshold_low?: number;
  threshold_high?: number;
  temperature?: number;
  calibration?: Record<string, any>;
  validation_metrics?: MetricsBlock;
  test_metrics?: MetricsBlock;
  metrics_scope?: string;
  split_policy?: string;
  limitations?: string[];
  notes?: string;
  upstream_reported?: Record<string, any>;
  robustness?: Array<Record<string, any>>;
  [key: string]: any;
}

export interface ModelsPayload {
  audio: ModelEntry[];
  video: ModelEntry[];
  defaults: { audio: string; video: string };
  datasets: Record<string, string>;
  separation_policy: string;
  database_records: Array<Record<string, any>>;
  [key: string]: any;
}

export interface ReportSummary {
  id: number;
  report_id: string;
  kind: 'ANALYSIS' | 'VERIFICATION';
  title: string;
  created_at: string;
  updated_at: string;
  analysis_job_id: string | null;
  verification_session_id: string | null;
}

export interface ReportSnapshot {
  id: number;
  report_id: string;
  kind: 'ANALYSIS' | 'VERIFICATION';
  title: string;
  created_at: string;
  generated_at: string;
  disclaimer: string;
  analysis: Record<string, any> | null;
  verification: Record<string, any> | null;
  audio_findings: Record<string, any> | null;
  video_findings: Record<string, any> | null;
  media_findings: { audio: string; video: string };
  evidence_references: Array<Record<string, any>>;
  model_information: Array<Record<string, any>>;
  limitations: string[];
  linked_verification_sessions: Array<Record<string, any>>;
}

export interface AuditEntry {
  id: number;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  actor_user_id: number | null;
  details: Record<string, any>;
  created_at: string;
  [key: string]: any;
}
