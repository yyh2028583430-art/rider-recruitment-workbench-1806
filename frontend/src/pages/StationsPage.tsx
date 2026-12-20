import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  DatePicker,
  Empty,
  Form,
  InputNumber,
  Modal,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  TimePicker,
  message,
  type TableProps,
} from 'antd';
import {
  EnvironmentOutlined,
  PlusOutlined,
} from '@ant-design/icons';
import dayjs, { type Dayjs } from 'dayjs';
import { api, errorMessage } from '../api/client';
import type { InterviewSlot, Paged, Station } from '../types';

type SlotModalState =
  | { station: Station; mode: 'create' }
  | { station: Station; mode: 'edit'; slot: InterviewSlot };

interface CreateSlotFormValues {
  date: Dayjs;
  range: [Dayjs, Dayjs];
  capacity: number;
}

interface EditSlotFormValues {
  capacity: number;
  status: 'open' | 'closed';
}

export default function StationsPage() {
  const [stations, setStations] = useState<Station[]>([]);
  const [slotsByStation, setSlotsByStation] = useState<Record<string, InterviewSlot[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [quotaInputs, setQuotaInputs] = useState<Record<string, number | null>>({});
  const [savingQuotaId, setSavingQuotaId] = useState<string | null>(null);
  const [slotModal, setSlotModal] = useState<SlotModalState | null>(null);
  const [slotSaving, setSlotSaving] = useState(false);
  const [slotError, setSlotError] = useState<string | null>(null);
  const [slotStatusSavingId, setSlotStatusSavingId] = useState<string | null>(null);
  const [createForm] = Form.useForm<CreateSlotFormValues>();
  const [editForm] = Form.useForm<EditSlotFormValues>();

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api<{ items: Station[] }>('/stations');
      const list = res.items ?? [];
      setStations(list);
      const nextQuota: Record<string, number | null> = {};
      list.forEach((s) => {
        nextQuota[s.id] = s.open_quota;
      });
      setQuotaInputs(nextQuota);
      const entries = await Promise.all(
        list.map(async (s) => {
          try {
            const r = await api<Paged<InterviewSlot>>('/interview-slots', {
              query: { station_id: s.id, page_size: 100 },
            });
            return [s.id, r.items ?? []] as const;
          } catch {
            return [s.id, [] as InterviewSlot[]] as const;
          }
        }),
      );
      const map: Record<string, InterviewSlot[]> = {};
      entries.forEach(([key, value]) => {
        map[key] = value;
      });
      setSlotsByStation(map);
    } catch (e) {
      setError(errorMessage(e, '加载站点失败'));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const reloadSlots = async (stationId: string) => {
    try {
      const r = await api<Paged<InterviewSlot>>('/interview-slots', {
        query: { station_id: stationId, page_size: 100 },
      });
      setSlotsByStation((prev) => ({ ...prev, [stationId]: r.items ?? [] }));
    } catch (e) {
      message.error(errorMessage(e, '刷新区间时段失败'));
    }
  };

  const saveQuota = async (station: Station) => {
    const value = quotaInputs[station.id];
    if (value === null || value === undefined || Number.isNaN(value) || value < 0) {
      message.warning('请输入不小于 0 的名额');
      return;
    }
    if (value === station.open_quota) {
      message.info('名额未发生变化');
      return;
    }
    setSavingQuotaId(station.id);
    try {
      await api(`/stations/${station.id}`, {
        method: 'PATCH',
        body: { open_quota: value },
      });
      message.success(`「${station.name}」剩余名额已更新为 ${value}`);
      await loadAll();
    } catch (e) {
      message.error(errorMessage(e, '保存名额失败'));
    } finally {
      setSavingQuotaId(null);
    }
  };

  const toggleSlotStatus = async (station: Station, slot: InterviewSlot) => {
    const nextStatus = slot.status === 'open' ? 'closed' : 'open';
    setSlotStatusSavingId(slot.id);
    try {
      await api(`/interview-slots/${slot.id}`, {
        method: 'PATCH',
        body: { status: nextStatus },
      });
      message.success(nextStatus === 'open' ? '时段已开放' : '时段已关闭');
      await reloadSlots(station.id);
    } catch (e) {
      message.error(errorMessage(e, '更新时段状态失败'));
    } finally {
      setSlotStatusSavingId(null);
    }
  };

  const handleSlotModalOk = async () => {
    if (!slotModal) return;
    setSlotError(null);
    try {
      if (slotModal.mode === 'create') {
        const values = await createForm.validateFields();
        const start = values.date
          .hour(values.range[0].hour())
          .minute(values.range[0].minute())
          .second(0)
          .millisecond(0);
        const end = values.date
          .hour(values.range[1].hour())
          .minute(values.range[1].minute())
          .second(0)
          .millisecond(0);
        if (!end.isAfter(start)) {
          setSlotError('结束时间必须晚于开始时间');
          return;
        }
        setSlotSaving(true);
        await api('/interview-slots', {
          method: 'POST',
          body: {
            station_id: slotModal.station.id,
            slot_start: start.toISOString(),
            slot_end: end.toISOString(),
            capacity: values.capacity,
          },
        });
        message.success('时段已创建');
      } else {
        const values = await editForm.validateFields();
        setSlotSaving(true);
        await api(`/interview-slots/${slotModal.slot.id}`, {
          method: 'PATCH',
          body: { capacity: values.capacity, status: values.status },
        });
        message.success('时段已更新');
      }
      setSlotModal(null);
      await loadAll();
    } catch (e) {
      if (e && typeof e === 'object' && 'errorFields' in e) return; // 表单校验错误由 Form 展示
      setSlotError(errorMessage(e, '保存时段失败'));
    } finally {
      setSlotSaving(false);
    }
  };

  const buildSlotColumns = (station: Station): TableProps<InterviewSlot>['columns'] => [
    {
      title: '时段',
      key: 'time',
      render: (_, slot) => {
        const s = dayjs(slot.slot_start);
        const e = dayjs(slot.slot_end);
        return (
          <span>
            <b>{s.format('MM-DD')}</b> {s.format('HH:mm')}–{e.format('HH:mm')}
          </span>
        );
      },
    },
    { title: '容量', dataIndex: 'capacity', width: 70 },
    { title: '已约', dataIndex: 'booked_count', width: 70 },
    {
      title: '剩余',
      key: 'remaining',
      width: 70,
      render: (_, slot) => {
        const remaining = Math.max(slot.capacity - slot.booked_count, 0);
        return <Tag color={remaining > 0 ? 'green' : 'default'}>{remaining}</Tag>;
      },
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 90,
      render: (value: string) =>
        value === 'open' ? <Tag color="success">开放</Tag> : <Tag>已关闭</Tag>,
    },
    {
      title: '操作',
      key: 'action',
      width: 128,
      render: (_, slot) => (
        <Space size={0}>
          <Button
            type="link"
            size="small"
            loading={slotStatusSavingId === slot.id}
            onClick={() => toggleSlotStatus(station, slot)}
          >
            {slot.status === 'open' ? '关闭' : '开放'}
          </Button>
          <Button
            type="link"
            size="small"
            onClick={() => {
              setSlotError(null);
              setSlotModal({ station, mode: 'edit', slot });
            }}
          >
            编辑
          </Button>
        </Space>
      ),
    },
  ];

  const totalQuota = stations.reduce((sum, s) => sum + (s.open_quota ?? 0), 0);

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h2 className="page-title">站点与名额</h2>
          <p className="page-desc">管理站点剩余名额（open_quota）与可预约面试时段。</p>
        </div>
        <Tag color="blue" className="page-count">
          共 {stations.length} 个站点 · 剩余名额合计 {totalQuota}
        </Tag>
      </div>

      {error && <Alert type="error" showIcon message={error} style={{ marginBottom: 12 }} />}

      <Spin spinning={loading}>
        {stations.length === 0 && !loading ? (
          <Card>
            <Empty description="暂无站点数据" />
          </Card>
        ) : (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            {stations.map((station) => (
              <Card
                key={station.id}
                className="station-card"
                title={
                  <Space size={8}>
                    <EnvironmentOutlined />
                    <span className="station-name">{station.name}</span>
                    <Tag bordered={false}>{station.area_text ?? '—'}</Tag>
                  </Space>
                }
                extra={
                  <span className="station-coord">
                    坐标 {Number(station.lat).toFixed(4)}, {Number(station.lng).toFixed(4)}
                  </span>
                }
              >
                <div className="station-quota-row">
                  <div className="station-quota">
                    <div className="station-quota-label">剩余名额 open_quota</div>
                    <div
                      className={`station-quota-value ${
                        station.open_quota === 0 ? 'is-zero' : ''
                      }`}
                    >
                      {station.open_quota}
                    </div>
                  </div>
                  <Space wrap align="center">
                    <span className="muted">调整名额</span>
                    <InputNumber
                      min={0}
                      precision={0}
                      value={quotaInputs[station.id] ?? station.open_quota}
                      onChange={(value) =>
                        setQuotaInputs((prev) => ({ ...prev, [station.id]: value }))
                      }
                      style={{ width: 96 }}
                    />
                    <Button
                      loading={savingQuotaId === station.id}
                      disabled={(quotaInputs[station.id] ?? station.open_quota) === station.open_quota}
                      onClick={() => saveQuota(station)}
                    >
                      保存名额
                    </Button>
                    <Button
                      type="primary"
                      icon={<PlusOutlined />}
                      onClick={() => {
                        setSlotError(null);
                        setSlotModal({ station, mode: 'create' });
                      }}
                    >
                      新建时段
                    </Button>
                  </Space>
                </div>
                <Table<InterviewSlot>
                  rowKey="id"
                  size="small"
                  columns={buildSlotColumns(station)}
                  dataSource={slotsByStation[station.id] ?? []}
                  pagination={false}
                  locale={{
                    emptyText: (
                      <Empty
                        image={Empty.PRESENTED_IMAGE_SIMPLE}
                        description="该站点暂无时段"
                      />
                    ),
                  }}
                />
              </Card>
            ))}
          </Space>
        )}
      </Spin>

      <Modal
        open={slotModal?.mode === 'create'}
        title={`新建时段 · ${slotModal?.station.name ?? ''}`}
        onCancel={() => setSlotModal(null)}
        onOk={handleSlotModalOk}
        okText="创建时段"
        cancelText="取消"
        confirmLoading={slotSaving}
        maskClosable={false}
        destroyOnClose
      >
        {slotError && (
          <Alert type="error" showIcon message={slotError} style={{ marginBottom: 12 }} />
        )}
        <Form<CreateSlotFormValues>
          key={`create-${slotModal?.station.id ?? ''}`}
          form={createForm}
          layout="vertical"
          preserve={false}
          initialValues={{
            date: dayjs().add(1, 'day'),
            range: [dayjs().hour(10).minute(0).second(0), dayjs().hour(11).minute(0).second(0)],
            capacity: 5,
          }}
        >
          <Form.Item name="date" label="日期" rules={[{ required: true, message: '请选择日期' }]}>
            <DatePicker style={{ width: '100%' }} format="YYYY-MM-DD" allowClear={false} />
          </Form.Item>
          <Form.Item
            name="range"
            label="时段（开始 – 结束）"
            rules={[{ required: true, message: '请选择时段' }]}
          >
            <TimePicker.RangePicker
              style={{ width: '100%' }}
              format="HH:mm"
              minuteStep={5}
              allowClear={false}
            />
          </Form.Item>
          <Form.Item
            name="capacity"
            label="容量"
            rules={[{ required: true, message: '请输入容量' }]}
          >
            <InputNumber min={1} precision={0} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        open={slotModal?.mode === 'edit'}
        title={`编辑时段 · ${slotModal?.mode === 'edit' ? slotModal.station.name : ''}`}
        onCancel={() => setSlotModal(null)}
        onOk={handleSlotModalOk}
        okText="保存"
        cancelText="取消"
        confirmLoading={slotSaving}
        maskClosable={false}
        destroyOnClose
      >
        {slotError && (
          <Alert type="error" showIcon message={slotError} style={{ marginBottom: 12 }} />
        )}
        {slotModal?.mode === 'edit' && (
          <Form<EditSlotFormValues>
            key={`edit-${slotModal.slot.id}`}
            form={editForm}
            layout="vertical"
            preserve={false}
            initialValues={{
              capacity: slotModal.slot.capacity,
              status: slotModal.slot.status,
            }}
          >
            <div className="modal-desc">
              时段：{dayjs(slotModal.slot.slot_start).format('YYYY-MM-DD HH:mm')} –{' '}
              {dayjs(slotModal.slot.slot_end).format('HH:mm')}（已预约 {slotModal.slot.booked_count} 人）
            </div>
            <Form.Item
              name="capacity"
              label="容量（不得小于已预约数）"
              rules={[{ required: true, message: '请输入容量' }]}
            >
              <InputNumber min={1} precision={0} style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="status" label="状态">
              <Select
                options={[
                  { value: 'open', label: '开放' },
                  { value: 'closed', label: '已关闭' },
                ]}
              />
            </Form.Item>
          </Form>
        )}
      </Modal>
    </div>
  );
}
