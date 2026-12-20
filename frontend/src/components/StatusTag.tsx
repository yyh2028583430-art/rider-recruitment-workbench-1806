import { Tag } from 'antd';
import {
  CheckCircleFilled,
  ExclamationCircleOutlined,
} from '@ant-design/icons';

export const STATUS_META: Record<string, { label: string; color: string }> = {
  new: { label: '新线索', color: 'default' },
  collecting: { label: '收集中', color: 'processing' },
  complete: { label: '信息完整', color: 'cyan' },
  booked: { label: '已预约', color: 'blue' },
  interviewed: { label: '已面试', color: 'purple' },
  hired: { label: '已录用', color: 'success' },
  rejected: { label: '不合适', color: 'error' },
  handoff: { label: '已转人工', color: 'warning' },
};

export const STATUS_OPTIONS = Object.entries(STATUS_META).map(([value, meta]) => ({
  value,
  label: meta.label,
}));

export function StatusTag({ status }: { status?: string | null }) {
  const meta = STATUS_META[status ?? ''] ?? { label: status ?? '-', color: 'default' };
  return <Tag color={meta.color}>{meta.label}</Tag>;
}

export const INTEREST_META: Record<string, { label: string; color: string }> = {
  high: { label: '高', color: 'red' },
  medium: { label: '中', color: 'orange' },
  low: { label: '低', color: 'blue' },
  unknown: { label: '未知', color: 'default' },
};

export const INTEREST_OPTIONS = Object.entries(INTEREST_META).map(([value, meta]) => ({
  value,
  label: meta.label,
}));

export function InterestTag({ level }: { level?: string | null }) {
  const meta = INTEREST_META[level ?? 'unknown'] ?? INTEREST_META.unknown;
  return (
    <Tag color={meta.color}>
      {meta.label}
    </Tag>
  );
}

/** 资格初筛建议：pass → ✓ 建议通过；warn → ! 需复核 */
export function ScreeningBadge({
  value,
  size = 'normal',
}: {
  value?: string | null;
  size?: 'normal' | 'large';
}) {
  const pass = value === 'pass';
  return (
    <span
      className={`screening-badge ${pass ? 'is-pass' : 'is-warn'} ${
        size === 'large' ? 'is-large' : ''
      }`}
    >
      {pass ? (
        <CheckCircleFilled />
      ) : (
        <ExclamationCircleOutlined />
      )}
      <span>{pass ? '✓ 建议通过' : '! 需复核'}</span>
    </span>
  );
}

export const JOB_TYPE_LABEL: Record<string, string> = {
  fulltime: '全职',
  parttime: '兼职',
  undecided: '待定',
};

export const HEALTH_CERT_LABEL: Record<string, string> = {
  none: '无',
  holding: '已持有',
  processing: '办理中',
  unknown: '未知',
};

export const BOOKING_STATUS_META: Record<string, { label: string; color: string }> = {
  booked: { label: '已预约', color: 'blue' },
  cancelled: { label: '已取消', color: 'default' },
  done: { label: '已完成', color: 'success' },
  no_show: { label: '未到面', color: 'warning' },
};

export function BookingStatusTag({ status }: { status?: string | null }) {
  const meta = BOOKING_STATUS_META[status ?? ''] ?? { label: status ?? '-', color: 'default' };
  return <Tag color={meta.color}>{meta.label}</Tag>;
}
