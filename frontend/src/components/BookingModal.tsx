import { useEffect, useMemo, useState } from 'react';
import { Alert, Empty, Modal, Radio, Spin, Tag, message } from 'antd';
import dayjs from 'dayjs';
import { api, errorMessage } from '../api/client';
import type {
  Booking,
  Candidate,
  InterviewSlot,
  Station,
  StationRecommendation,
} from '../types';

interface BookingModalProps {
  open: boolean;
  candidate: Candidate;
  stations: Station[];
  mode: 'create' | 'reschedule';
  booking?: Booking | null;
  onClose: () => void;
  onSuccess: () => void;
}

function slotRemaining(slot: InterviewSlot): number {
  if (typeof slot.remaining === 'number') return slot.remaining;
  return Math.max(slot.capacity - slot.booked_count, 0);
}

function formatSlotRange(slot: InterviewSlot): string {
  const start = dayjs(slot.slot_start);
  const end = dayjs(slot.slot_end);
  return `${start.format('MM-DD')} ${start.format('HH:mm')}–${end.format('HH:mm')}`;
}

/**
 * 确认面试 / 改约弹窗：
 * - 推荐站点：GET /stations/recommendations?lat&lng&limit（按距离 + 剩余名额）
 * - 选中站点后列出可约时段；提交 POST /bookings 或 POST /bookings/{id}/reschedule
 * - 名额并发由后端行锁保证不超卖，409 时在弹窗内展示错误
 */
export default function BookingModal({
  open,
  candidate,
  stations,
  mode,
  booking,
  onClose,
  onSuccess,
}: BookingModalProps) {
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [recs, setRecs] = useState<StationRecommendation[]>([]);
  const [stationId, setStationId] = useState<string | null>(null);
  const [slotId, setSlotId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  // 推荐中心点：优先候选人意向站点坐标，否则第一个站点
  const center = useMemo(() => {
    const preferred =
      stations.find((s) => s.id === candidate.station_id) ?? stations[0];
    return preferred ? { lat: preferred.lat, lng: preferred.lng } : null;
  }, [stations, candidate.station_id]);

  useEffect(() => {
    if (!open) return;
    setSubmitError(null);
    setSlotId(null);
    if (!center) {
      setRecs([]);
      setStationId(null);
      setLoadError(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    api<{ items: StationRecommendation[] }>('/stations/recommendations', {
      query: { lat: center.lat, lng: center.lng, limit: 5 },
    })
      .then((res) => {
        if (cancelled) return;
        const items = res.items ?? [];
        setRecs(items);
        setStationId(items.length > 0 ? items[0].station.id : null);
      })
      .catch((e) => {
        if (!cancelled) setLoadError(errorMessage(e, '加载推荐站点失败'));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, center?.lat, center?.lng]);

  const selectedRec = recs.find((r) => r.station.id === stationId) ?? null;
  const slots = (selectedRec?.available_slots ?? []).filter((s) =>
    mode === 'reschedule' && booking ? s.id !== booking.slot_id : true,
  );

  const submit = async () => {
    if (!stationId || !slotId) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      if (mode === 'reschedule' && booking) {
        await api(`/bookings/${booking.id}/reschedule`, {
          method: 'POST',
          body: { slot_id: slotId, station_id: stationId },
        });
        message.success('改约成功');
      } else {
        await api('/bookings', {
          method: 'POST',
          body: { candidate_id: candidate.id, station_id: stationId, slot_id: slotId },
        });
        message.success('预约成功');
      }
      onSuccess();
    } catch (e) {
      setSubmitError(errorMessage(e, '提交失败，请稍后重试'));
    } finally {
      setSubmitting(false);
    }
  };

  const title = mode === 'reschedule' ? '改约 · 选择新的站点与时段' : '确认面试 · 选择站点与时段';

  return (
    <Modal
      open={open}
      title={title}
      width={780}
      onCancel={onClose}
      onOk={submit}
      okText={mode === 'reschedule' ? '确认改约' : '确认预约'}
      cancelText="取消"
      confirmLoading={submitting}
      okButtonProps={{ disabled: !stationId || !slotId || loading }}
      maskClosable={false}
      destroyOnClose
    >
      <div className="booking-candidate-line">
        候选人：<b>{candidate.name_masked}</b>
        <span className="masked-phone">{candidate.phone_masked}</span>
        {center && (
          <span className="booking-center">推荐中心：{candidate.station_name ?? '默认站点'}</span>
        )}
      </div>
      {submitError && (
        <Alert
          type="error"
          showIcon
          message={submitError}
          style={{ marginBottom: 12 }}
        />
      )}
      {loading ? (
        <div className="booking-loading">
          <Spin tip="加载推荐站点…" />
        </div>
      ) : loadError ? (
        <Alert type="error" showIcon message={loadError} />
      ) : !center ? (
        <Alert type="warning" showIcon message="暂无站点数据，请先在「站点与名额」中创建站点。" />
      ) : recs.length === 0 ? (
        <Empty description="暂无可预约站点（所有站点名额已满或暂无站点）" />
      ) : (
        <div className="booking-grid">
          <div className="booking-col">
            <div className="booking-col-title">推荐站点（按距离 + 剩余名额）</div>
            <Radio.Group
              value={stationId}
              onChange={(e) => {
                setStationId(e.target.value);
                setSlotId(null);
              }}
              className="booking-station-group"
            >
              {recs.map((r) => (
                <Radio
                  key={r.station.id}
                  value={r.station.id}
                  className={`booking-station-item ${
                    stationId === r.station.id ? 'is-active' : ''
                  }`}
                >
                  <div className="booking-station-name">
                    {r.station.name}
                    <Tag color="green">剩余 {r.station.open_quota} 个名额</Tag>
                  </div>
                  <div className="booking-station-meta">
                    距离 {Number(r.distance_km ?? 0).toFixed(2)} km ·{' '}
                    {r.station.area_text ?? '—'}
                  </div>
                </Radio>
              ))}
            </Radio.Group>
          </div>
          <div className="booking-col">
            <div className="booking-col-title">可约时段</div>
            {!selectedRec || slots.length === 0 ? (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description="该站点暂无可约时段"
              />
            ) : (
              <Radio.Group
                value={slotId}
                onChange={(e) => setSlotId(e.target.value)}
                className="booking-slot-group"
              >
                {slots.map((s) => (
                  <Radio
                    key={s.id}
                    value={s.id}
                    className={`booking-slot-item ${slotId === s.id ? 'is-active' : ''}`}
                  >
                    <span>{formatSlotRange(s)}</span>
                    <span className="booking-slot-remain">余 {slotRemaining(s)}</span>
                  </Radio>
                ))}
              </Radio.Group>
            )}
          </div>
        </div>
      )}
    </Modal>
  );
}
