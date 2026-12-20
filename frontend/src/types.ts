export interface Employee {
  id: string;
  username: string;
  name: string;
  employee_no: string;
  role: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  employee: Employee;
}

export interface Station {
  id: string;
  name: string;
  area_text?: string | null;
  lat: number;
  lng: number;
  open_quota: number;
  created_at?: string;
  updated_at?: string;
}

export type BookingStatus = 'booked' | 'cancelled' | 'done' | 'no_show';

export interface Booking {
  id: string;
  candidate_id: string;
  station_id: string;
  station_name?: string | null;
  slot_id: string;
  slot_start: string;
  slot_end: string;
  status: BookingStatus;
  cancel_reason?: string | null;
  created_at?: string;
  updated_at?: string;
}

export type CandidateStatus =
  | 'new'
  | 'collecting'
  | 'complete'
  | 'booked'
  | 'interviewed'
  | 'hired'
  | 'rejected'
  | 'handoff';

export type JobType = 'fulltime' | 'parttime' | 'undecided';
export type HealthCert = 'none' | 'holding' | 'processing' | 'unknown';
export type InterestLevel = 'high' | 'medium' | 'low' | 'unknown';
export type ScreeningSuggestion = 'pass' | 'warn';

export interface Candidate {
  id: string;
  name_token: string;
  phone_token: string;
  name_masked: string;
  phone_masked: string;
  birth_ym: string | null;
  area_text: string | null;
  job_type: JobType;
  has_ebike: boolean | null;
  start_text: string | null;
  experience_text: string | null;
  health_cert: HealthCert;
  source_channel: string;
  station_id: string | null;
  station_name?: string | null;
  status: CandidateStatus;
  interest_level: InterestLevel;
  screening_suggestion: ScreeningSuggestion;
  conversation_summary: string | null;
  ai_extracted: {
    confidence?: Record<string, number>;
    screening_reasons?: string[];
    [key: string]: unknown;
  } | null;
  consent_version: string | null;
  consent_at: string | null;
  retention_until: string | null;
  created_at: string;
  updated_at: string;
  lead_id?: string | null;
  active_booking?: Booking | null;
}

export interface FieldChange {
  id: string;
  field_name: string;
  old_value: unknown;
  new_value: unknown;
  changed_by?: string | null;
  changed_by_name?: string | null;
  reason?: string | null;
  created_at: string;
}

export interface InterviewSlot {
  id: string;
  station_id: string;
  slot_start: string;
  slot_end: string;
  capacity: number;
  booked_count: number;
  remaining?: number;
  status: 'open' | 'closed';
}

export interface StationRecommendation {
  station: Station;
  distance_km: number;
  available_slots: InterviewSlot[];
}

export interface Paged<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ScheduleItem {
  booking_id: string;
  candidate_id: string;
  candidate_name_masked: string;
  candidate_phone_masked: string;
  candidate_status: string;
  station_id: string;
  station_name: string;
  slot_start: string;
  slot_end: string;
  booking_status: string;
  interest_level: string;
}

export interface ScheduleDay {
  date: string;
  weekday: string;
  items: ScheduleItem[];
}

export interface ScheduleResponse {
  view: 'day' | 'week';
  date: string;
  from: string;
  to: string;
  days: ScheduleDay[];
}
