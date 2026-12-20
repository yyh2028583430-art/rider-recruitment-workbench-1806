import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Form,
  Input,
  Modal,
  Row,
  Select,
  Space,
  Spin,
  Tag,
  Timeline,
  message,
} from 'antd';
import {
  ArrowLeftOutlined,
  CalendarOutlined,
  EditOutlined,
  EyeOutlined,
  HistoryOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { useNavigate, useParams } from 'react-router-dom';
import { api, errorMessage } from '../api/client';
import BookingModal from '../components/BookingModal';
import ReasonModal from '../components/ReasonModal';
import RevealPhoneModal from '../components/RevealPhoneModal';
import {
  BookingStatusTag,
  HEALTH_CERT_LABEL,
  INTEREST_META,
  INTEREST_OPTIONS,
  InterestTag,
  JOB_TYPE_LABEL,
  StatusTag,
  ScreeningBadge,
} from '../components/StatusTag';
import type {
  Candidate,
  CandidateStatus,
  FieldChange,
  HealthCert,
  InterestLevel,
  JobType,
  Paged,
  ScreeningSuggestion,
  Station,
} from '../types';

type ReasonAction = 'rejected' | 'handoff' | 'cancel';

interface EditFormValues {
  birth_ym?: string | null;
  area_text?: string | null;
  job_type?: JobType;
  has_ebike?: boolean | null;
  start_text?: string | null;
  experience_text?: string | null;
  health_cert?: HealthCert;
  station_id?: string | null;
  interest_level?: InterestLevel;
  screening_suggestion?: ScreeningSuggestion;
  conversation_summary?: string | null;
}

const EDIT_KEYS: (keyof EditFormValues)[] = [
  'birth_ym',
  'area_text',
  'job_type',
  'has_ebike',
  'start_text',
  'experience_text',
  'health_cert',
  'station_id',
  'interest_level',
  'screening_suggestion',
  'conversation_summary',
];

const FIELD_LABEL: Record<string, string> = {
  birth_ym: '出生年月',
  area_text: '区域',
  job_type: '求职类型',
  has_ebike: '是否有电动车',
  start_text: '到岗时间',
  experience_text: '经验',
  health_cert: '健康证',
  station_id: '意向站点',
  interest_level: '兴趣等级',
  screening_suggestion: '资格初筛建议',
  conversation_summary: '对话摘要',
};

const TERMINAL_STATUSES: CandidateStatus[] = ['hired', 'rejected', 'handoff'];

function normalizeFieldValue(value: unknown): unknown {
  if (value === undefined || value === null) return null;
  if (typeof value === 'string') {
    const trimmed = value.trim();
    return trimmed === '' ? null : trimmed;
  }
  return value;
}

function formatFieldValue(field: string, value: unknown, stationNameById: Record<string, string>): string {
  if (value === null || value === undefined || value === '') return '（空）';
  if (typeof value === 'boolean') {
    if (field === 'has_ebike') return value ? '有' : '无';
    return value ? '是' : '否';
  }
  if (field === 'job_type') return JOB_TYPE_LABEL[String(value)] ?? String(value);
  if (field === 'health_cert') return HEALTH_CERT_LABEL[String(value)] ?? String(value);
  if (field === 'interest_level') return INTEREST_META[String(value)]?.label ?? String(value);
  if (field === 'screening_suggestion') return value === 'pass' ? '✓ 建议通过' : '! 需复核';
  if (field === 'station_id') return stationNameById[String(value)] ?? String(value);
  const text = typeof value === 'string' ? value : JSON.stringify(value);
  return text.length > 80 ? `${text.slice(0, 80)}…` : text;
}

function formatBookingRange(start: string, end: string): string {
  const s = dayjs(start);
  const e = dayjs(end);
  return `${s.format('YYYY-MM-DD HH:mm')} – ${e.format('HH:mm')}`;
}

export default function CandidateDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();

  const [candidate, setCandidate] = useState<Candidate | null>(null);
  const [changes, setChanges] = useState<FieldChange[]>([]);
  const [stations, setStations] = useState<Station[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [revealOpen, setRevealOpen] = useState(false);
  const [bookingOpen, setBookingOpen] = useState(false);
  const [bookingMode, setBookingMode] = useState<'create' | 'reschedule'>('create');

  const [reasonAction, setReasonAction] = useState<ReasonAction | null>(null);
  const [actionLoading, setActionLoading] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const [editOpen, setEditOpen] = useState(false);
  const [editLoading, setEditLoading] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const [editInitial, setEditInitial] = useState<EditFormValues>({});
  const [editReason, setEditReason] = useState('');
  const [editForm] = Form.useForm<EditFormValues>();

  // 初次加载 / 切换候选人
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    setCandidate(null);
    setChanges([]);
    if (!id) {
      setLoading(false);
      return;
    }
    (async () => {
      try {
        const [c, ch, st] = await Promise.all([
          api<Candidate>(`/candidates/${id}`),
          api<Paged<FieldChange>>(`/candidates/${id}/changes`, {
            query: { page: 1, page_size: 50 },
          }).catch(() => ({ items: [], total: 0, page: 1, page_size: 50 }) as Paged<FieldChange>),
          api<{ items: Station[] }>('/stations').catch(() => ({ items: [] as Station[] })),
        ]);
        if (cancelled) return;
        setCandidate(c);
        setChanges(ch.items ?? []);
        setStations(st.items ?? []);
      } catch (e) {
        if (!cancelled) setLoadError(errorMessage(e, '加载候选人详情失败'));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id]);

  const reload = useCallback(async () => {
    if (!id) return;
    try {
      const [c, ch] = await Promise.all([
        api<Candidate>(`/candidates/${id}`),
        api<Paged<FieldChange>>(`/candidates/${id}/changes`, {
          query: { page: 1, page_size: 50 },
        }),
      ]);
      setCandidate(c);
      setChanges(ch.items ?? []);
    } catch (e) {
      message.error(errorMessage(e, '刷新候选人信息失败'));
    }
  }, [id]);

  const stationNameById = useMemo(() => {
    const map: Record<string, string> = {};
    stations.forEach((s) => {
      map[s.id] = s.name;
    });
    return map;
  }, [stations]);

  const doTransition = async (toStatus: CandidateStatus, reason?: string) => {
    if (!candidate) return;
    setActionLoading(true);
    setActionError(null);
    try {
      const body: Record<string, unknown> = { to_status: toStatus };
      if (reason !== undefined && reason.trim() !== '') body.reason = reason.trim();
      await api<Candidate>(`/candidates/${candidate.id}/transitions`, { method: 'POST', body });
      message.success('操作成功');
      setReasonAction(null);
      await reload();
    } catch (e) {
      const text = errorMessage(e, '操作失败');
      if (reasonAction) setActionError(text);
      else message.error(text);
    } finally {
      setActionLoading(false);
    }
  };

  const doCancelBooking = async (reason: string) => {
    const booking = candidate?.active_booking;
    if (!booking) return;
    setActionLoading(true);
    setActionError(null);
    try {
      await api(`/bookings/${booking.id}/cancel`, {
        method: 'POST',
        body: reason.trim() ? { reason: reason.trim() } : {},
      });
      message.success('预约已取消，名额已释放');
      setReasonAction(null);
      await reload();
    } catch (e) {
      setActionError(errorMessage(e, '取消预约失败'));
    } finally {
      setActionLoading(false);
    }
  };

  const openEdit = () => {
    if (!candidate) return;
    setEditError(null);
    setEditReason('');
    setEditInitial({
      birth_ym: candidate.birth_ym ?? undefined,
      area_text: candidate.area_text ?? undefined,
      job_type: candidate.job_type,
      has_ebike: candidate.has_ebike === null || candidate.has_ebike === undefined
        ? undefined
        : candidate.has_ebike,
      start_text: candidate.start_text ?? undefined,
      experience_text: candidate.experience_text ?? undefined,
      health_cert: candidate.health_cert,
      station_id: candidate.station_id ?? undefined,
      interest_level: candidate.interest_level,
      screening_suggestion: candidate.screening_suggestion,
      conversation_summary: candidate.conversation_summary ?? undefined,
    });
    setEditOpen(true);
  };

  const submitEdit = async () => {
    if (!candidate) return;
    let values: EditFormValues;
    try {
      values = await editForm.validateFields();
    } catch {
      return;
    }
    const fields: Record<string, unknown> = {};
    const current = candidate as unknown as Record<string, unknown>;
    EDIT_KEYS.forEach((key) => {
      const nextVal = normalizeFieldValue(values[key]);
      const prevVal = normalizeFieldValue(current[key]);
      if (JSON.stringify(nextVal) !== JSON.stringify(prevVal)) {
        fields[key] = nextVal;
      }
    });
    if (Object.keys(fields).length === 0) {
      message.info('画像没有修改');
      setEditOpen(false);
      return;
    }
    setEditLoading(true);
    setEditError(null);
    try {
      const body: Record<string, unknown> = { fields };
      if (editReason.trim()) body.reason = editReason.trim();
      await api(`/candidates/${candidate.id}`, { method: 'PATCH', body });
      message.success('画像已更新并记录修改留痕');
      setEditOpen(false);
      await reload();
    } catch (e) {
      setEditError(errorMessage(e, '保存失败'));
    } finally {
      setEditLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="page-loading">
        <Spin size="large" />
        <div className="page-loading-text">加载候选人详情…</div>
      </div>
    );
  }

  if (loadError || !candidate) {
    return (
      <div className="page">
        <Alert
          type="error"
          showIcon
          message={loadError ?? '候选人不存在'}
          action={
            <Button size="small" onClick={() => navigate('/candidates')}>
              返回列表
            </Button>
          }
        />
      </div>
    );
  }

  const isTerminal = TERMINAL_STATUSES.includes(candidate.status);
  const aiExtracted = candidate.ai_extracted ?? {};
  const reasons = Array.isArray(aiExtracted.screening_reasons)
    ? aiExtracted.screening_reasons.filter((r): r is string => typeof r === 'string')
    : [];
  const activeBooking = candidate.active_booking ?? null;

  const profileItems = [
    { key: 'birth_ym', label: '出生年月', children: candidate.birth_ym ?? '—' },
    { key: 'area_text', label: '区域', children: candidate.area_text ?? '—' },
    { key: 'job_type', label: '求职类型', children: JOB_TYPE_LABEL[candidate.job_type] ?? candidate.job_type },
    {
      key: 'has_ebike',
      label: '是否有电动车',
      children:
        candidate.has_ebike === null || candidate.has_ebike === undefined
          ? '—'
          : candidate.has_ebike
            ? '有'
            : '无',
    },
    { key: 'start_text', label: '到岗时间', children: candidate.start_text ?? '—' },
    {
      key: 'health_cert',
      label: '健康证',
      children: HEALTH_CERT_LABEL[candidate.health_cert] ?? candidate.health_cert,
    },
    {
      key: 'station',
      label: '意向站点',
      children: candidate.station_name ?? stationNameById[candidate.station_id ?? ''] ?? '未分配',
    },
    {
      key: 'source',
      label: '来源渠道',
      children: candidate.source_channel || '—',
    },
    {
      key: 'experience',
      label: '经验',
      span: 2,
      children: candidate.experience_text ?? '—',
    },
    {
      key: 'consent',
      label: '同意书',
      span: 2,
      children: (
        <span className="muted">
          {candidate.consent_version ? `版本 ${candidate.consent_version}` : '未记录'}
          {candidate.consent_at ? ` · 同意时间 ${dayjs(candidate.consent_at).format('YYYY-MM-DD HH:mm')}` : ''}
          {candidate.retention_until
            ? ` · 保留至 ${dayjs(candidate.retention_until).format('YYYY-MM-DD')}`
            : ''}
        </span>
      ),
    },
  ];

  const reasonModalConfig =
    reasonAction === 'rejected'
      ? {
          title: '标记不合适',
          description:
            '请填写「不合适原因」（必填）。未填写原因时无法提交；后端同样会校验并返回 REASON_REQUIRED。',
          placeholder: '如：无法满足到岗时间要求',
          required: true,
          confirmText: '确认标记不合适',
          danger: true,
        }
      : reasonAction === 'handoff'
        ? {
            title: '转人工跟进',
            description: '将候选人转交人工（招聘专员）继续跟进，可填写备注。',
            placeholder: '备注（可选），如：需主管确认薪资',
            required: false,
            confirmText: '确认转人工',
            danger: false,
          }
        : reasonAction === 'cancel'
          ? {
              title: '取消预约',
              description: '取消后将释放站点名额与时段，候选人回到「信息完整」状态。',
              placeholder: '取消原因（可选），如：候选人临时有事',
              required: false,
              confirmText: '确认取消预约',
              danger: true,
            }
          : null;

  return (
    <div className="page">
      <Card className="detail-header">
        <div className="detail-header-row">
          <Space size={10} wrap align="center">
            <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/candidates')}>
              返回列表
            </Button>
            <span className="detail-name">{candidate.name_masked}</span>
            <span className="masked-phone detail-phone">{candidate.phone_masked}</span>
            <StatusTag status={candidate.status} />
            <InterestTag level={candidate.interest_level} />
            <Tag bordered={false}>来源：{candidate.source_channel}</Tag>
          </Space>
          <Button type="primary" icon={<EyeOutlined />} onClick={() => setRevealOpen(true)}>
            查看完整手机号
          </Button>
        </div>
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={16}>
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <Card
              className="detail-card"
              title="资格初筛建议"
              extra={<span className="muted">AI 预筛建议，最终由招聘专员确认</span>}
            >
              <div className="screening-row">
                <ScreeningBadge value={candidate.screening_suggestion} size="large" />
                <div className="screening-reasons">
                  <div className="screening-reasons-title">初筛依据</div>
                  {reasons.length > 0 ? (
                    <ul>
                      {reasons.map((reason, idx) => (
                        <li key={idx}>{reason}</li>
                      ))}
                    </ul>
                  ) : (
                    <span className="muted">暂无 AI 初筛依据</span>
                  )}
                </div>
              </div>
            </Card>

            <Card
              className="detail-card"
              title="AI 画像档案"
              extra={
                <Button type="link" icon={<EditOutlined />} onClick={openEdit}>
                  编辑画像
                </Button>
              }
            >
              <Descriptions bordered size="small" column={2} items={profileItems} />
              <div className="ai-note">
                AI 抽取字段可人工修正；每次修改都会写入修改记录（字段、旧值 → 新值、修改人、时间、原因）。
              </div>
            </Card>

            <Card
              className="detail-card"
              title={
                <span>
                  <HistoryOutlined /> 修改记录
                </span>
              }
              extra={<Tag>{changes.length} 条</Tag>}
            >
              {changes.length === 0 ? (
                <div className="muted">暂无修改记录（通过「编辑画像」修改字段后会在此留痕）。</div>
              ) : (
                <Timeline
                  items={changes.map((change) => ({
                    key: change.id,
                    color: 'blue',
                    children: (
                      <div className="change-item">
                        <div>
                          <b>{FIELD_LABEL[change.field_name] ?? change.field_name}</b>
                          {'：'}
                          <span className="change-old">
                            {formatFieldValue(change.field_name, change.old_value, stationNameById)}
                          </span>
                          {' → '}
                          <span className="change-new">
                            {formatFieldValue(change.field_name, change.new_value, stationNameById)}
                          </span>
                        </div>
                        <div className="change-meta">
                          {dayjs(change.created_at).format('YYYY-MM-DD HH:mm')}
                          {change.changed_by_name ? ` · ${change.changed_by_name}` : ''}
                          {change.reason ? ` · 原因：${change.reason}` : ''}
                        </div>
                      </div>
                    ),
                  }))}
                />
              )}
            </Card>
          </Space>
        </Col>

        <Col xs={24} lg={8}>
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <Card className="detail-card" title="操作">
              {activeBooking && candidate.status === 'booked' && (
                <div className="active-booking">
                  <div className="active-booking-title">当前预约</div>
                  <div className="active-booking-station">
                    {activeBooking.station_name ?? candidate.station_name ?? '—'}
                  </div>
                  <div className="active-booking-time">
                    {formatBookingRange(activeBooking.slot_start, activeBooking.slot_end)}
                  </div>
                  <BookingStatusTag status={activeBooking.status} />
                </div>
              )}
              <Space direction="vertical" size={10} style={{ width: '100%' }}>
                {candidate.status === 'new' && (
                  <Button
                    type="primary"
                    block
                    loading={actionLoading}
                    onClick={() => doTransition('collecting')}
                  >
                    开始信息收集
                  </Button>
                )}
                {candidate.status === 'collecting' && (
                  <Button
                    type="primary"
                    block
                    loading={actionLoading}
                    onClick={() => doTransition('complete')}
                  >
                    完成信息收集
                  </Button>
                )}
                {candidate.status === 'complete' && (
                  <Button
                    type="primary"
                    block
                    icon={<CalendarOutlined />}
                    onClick={() => {
                      setBookingMode('create');
                      setBookingOpen(true);
                    }}
                  >
                    确认面试（预约）
                  </Button>
                )}
                {candidate.status === 'booked' && (
                  <>
                    <Button
                      type="primary"
                      block
                      icon={<CalendarOutlined />}
                      onClick={() => {
                        setBookingMode('reschedule');
                        setBookingOpen(true);
                      }}
                    >
                      改约
                    </Button>
                    <Button
                      block
                      loading={actionLoading}
                      onClick={() => doTransition('interviewed')}
                    >
                      标记已面试
                    </Button>
                    <Button
                      danger
                      block
                      onClick={() => {
                        setActionError(null);
                        setReasonAction('cancel');
                      }}
                    >
                      取消预约
                    </Button>
                  </>
                )}
                {candidate.status === 'interviewed' && (
                  <Button
                    type="primary"
                    block
                    loading={actionLoading}
                    onClick={() => doTransition('hired')}
                  >
                    录用
                  </Button>
                )}
                {!isTerminal && (
                  <>
                    <Button
                      danger
                      block
                      onClick={() => {
                        setActionError(null);
                        setReasonAction('rejected');
                      }}
                    >
                      标记不合适
                    </Button>
                    <Button
                      block
                      onClick={() => {
                        setActionError(null);
                        setReasonAction('handoff');
                      }}
                    >
                      转人工跟进
                    </Button>
                  </>
                )}
                {isTerminal && (
                  <Alert
                    type="info"
                    showIcon
                    message="该候选人已进入终态"
                    description="终态（已录用 / 不合适 / 已转人工）不可再变更状态；如需重新跟进请转人工处理。"
                  />
                )}
              </Space>
            </Card>

            <Card className="detail-card" title="对话摘要">
              {candidate.conversation_summary ? (
                <p className="summary-text">{candidate.conversation_summary}</p>
              ) : (
                <span className="muted">暂无对话摘要（可通过「编辑画像」补充）。</span>
              )}
            </Card>
          </Space>
        </Col>
      </Row>

      <RevealPhoneModal
        open={revealOpen}
        candidateId={candidate.id}
        phoneToken={candidate.phone_token}
        phoneMasked={candidate.phone_masked}
        onClose={() => setRevealOpen(false)}
      />

      <BookingModal
        open={bookingOpen}
        candidate={candidate}
        stations={stations}
        mode={bookingMode}
        booking={activeBooking}
        onClose={() => setBookingOpen(false)}
        onSuccess={() => {
          setBookingOpen(false);
          reload();
        }}
      />

      {reasonModalConfig && (
        <ReasonModal
          key={reasonAction}
          open={Boolean(reasonAction)}
          title={reasonModalConfig.title}
          description={reasonModalConfig.description}
          placeholder={reasonModalConfig.placeholder}
          required={reasonModalConfig.required}
          confirmText={reasonModalConfig.confirmText}
          danger={reasonModalConfig.danger}
          loading={actionLoading}
          errorText={actionError}
          onCancel={() => {
            setReasonAction(null);
            setActionError(null);
          }}
          onSubmit={(reason) => {
            if (reasonAction === 'rejected') doTransition('rejected', reason);
            else if (reasonAction === 'handoff') doTransition('handoff', reason);
            else if (reasonAction === 'cancel') doCancelBooking(reason);
          }}
        />
      )}

      <Modal
        open={editOpen}
        title="编辑 AI 画像（修改留痕）"
        width={720}
        onCancel={() => setEditOpen(false)}
        onOk={submitEdit}
        okText="保存修改"
        cancelText="取消"
        confirmLoading={editLoading}
        maskClosable={false}
        destroyOnClose
      >
        {editError && (
          <Alert type="error" showIcon message={editError} style={{ marginBottom: 12 }} />
        )}
        <Alert
          type="info"
          showIcon
          message="仅提交发生变化的字段；每次字段变更会记录修改人、时间与原因（修改记录）。"
          style={{ marginBottom: 12 }}
        />
        <Form<EditFormValues>
          form={editForm}
          layout="vertical"
          initialValues={editInitial}
          requiredMark={false}
        >
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item
                name="birth_ym"
                label="出生年月"
                rules={[{ pattern: /^\d{4}-(0[1-9]|1[0-2])$/, message: '格式：YYYY-MM，如 1998-05' }]}
              >
                <Input placeholder="YYYY-MM" allowClear autoComplete="off" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="area_text" label="区域（区/街道）">
                <Input placeholder="如 高新区/云栖路" allowClear autoComplete="off" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="job_type" label="求职类型">
                <Select
                  options={[
                    { value: 'fulltime', label: '全职' },
                    { value: 'parttime', label: '兼职' },
                    { value: 'undecided', label: '待定' },
                  ]}
                />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="has_ebike" label="是否有电动车">
                <Select
                  allowClear
                  placeholder="未知"
                  options={[
                    { value: true, label: '有' },
                    { value: false, label: '无' },
                  ]}
                />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="start_text" label="到岗时间">
                <Input placeholder="如 一周内" allowClear autoComplete="off" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="health_cert" label="健康证">
                <Select
                  options={Object.entries(HEALTH_CERT_LABEL).map(([value, label]) => ({
                    value,
                    label,
                  }))}
                />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="station_id" label="意向站点">
                <Select
                  allowClear
                  placeholder="未分配"
                  options={stations.map((s) => ({ value: s.id, label: s.name }))}
                />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="interest_level" label="兴趣等级">
                <Select options={INTEREST_OPTIONS} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="screening_suggestion" label="资格初筛建议">
                <Select
                  options={[
                    { value: 'pass', label: '✓ 建议通过' },
                    { value: 'warn', label: '! 需复核' },
                  ]}
                />
              </Form.Item>
            </Col>
            <Col span={24}>
              <Form.Item name="experience_text" label="经验">
                <Input.TextArea rows={2} allowClear autoComplete="off" />
              </Form.Item>
            </Col>
            <Col span={24}>
              <Form.Item name="conversation_summary" label="对话摘要">
                <Input.TextArea rows={3} allowClear autoComplete="off" />
              </Form.Item>
            </Col>
            <Col span={24}>
              <div className="modal-field-label">修改原因（可选）</div>
              <Input
                value={editReason}
                onChange={(e) => setEditReason(e.target.value)}
                placeholder="如：电话补充信息"
                maxLength={200}
                autoComplete="off"
              />
            </Col>
          </Row>
        </Form>
      </Modal>
    </div>
  );
}
