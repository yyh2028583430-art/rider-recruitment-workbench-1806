import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  DatePicker,
  Empty,
  Segmented,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  type TableProps,
} from 'antd';
import { ReloadOutlined } from '@ant-design/icons';
import dayjs, { type Dayjs } from 'dayjs';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { api, errorMessage } from '../api/client';
import {
  BookingStatusTag,
  InterestTag,
  StatusTag,
} from '../components/StatusTag';
import type { ScheduleItem, ScheduleResponse, Station } from '../types';

type ViewMode = 'day' | 'week';

function timeRange(start: string, end: string): string {
  const s = dayjs(start);
  const e = dayjs(end);
  return `${s.format('HH:mm')}–${e.format('HH:mm')}`;
}

export default function SchedulePage() {
  const navigate = useNavigate();
  // 支持深链：/schedule?view=day|week&date=YYYY-MM-DD&station_id=...
  const [searchParams, setSearchParams] = useSearchParams();
  const initialDateParam = searchParams.get('date');
  const initialDate =
    initialDateParam && dayjs(initialDateParam).isValid() ? dayjs(initialDateParam) : dayjs();
  const [view, setView] = useState<ViewMode>(searchParams.get('view') === 'week' ? 'week' : 'day');
  const [date, setDate] = useState<Dayjs>(initialDate);
  const [stationId, setStationId] = useState<string | undefined>(
    searchParams.get('station_id') ?? undefined,
  );
  const [stations, setStations] = useState<Station[]>([]);
  const [data, setData] = useState<ScheduleResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // 视图/日期/站点变化时同步到地址栏（便于刷新与分享链接）
  useEffect(() => {
    const next = new URLSearchParams();
    next.set('view', view);
    next.set('date', date.format('YYYY-MM-DD'));
    if (stationId) next.set('station_id', stationId);
    setSearchParams(next, { replace: true });
  }, [view, date, stationId, setSearchParams]);

  useEffect(() => {
    let cancelled = false;
    api<{ items: Station[] }>('/stations')
      .then((res) => {
        if (!cancelled) setStations(res.items ?? []);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);

  const fetchSchedule = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api<ScheduleResponse>('/schedules', {
        query: {
          view,
          date: date.format('YYYY-MM-DD'),
          station_id: stationId,
        },
      });
      setData(res);
    } catch (e) {
      setError(errorMessage(e, '加载面试日程失败'));
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [view, date, stationId]);

  useEffect(() => {
    fetchSchedule();
  }, [fetchSchedule]);

  const dayItems: ScheduleItem[] = data?.days?.[0]?.items ?? [];

  const columns: TableProps<ScheduleItem>['columns'] = [
    {
      title: '时间',
      key: 'time',
      width: 130,
      render: (_, record) => (
        <span className="schedule-time">{timeRange(record.slot_start, record.slot_end)}</span>
      ),
    },
    {
      title: '候选人',
      key: 'candidate',
      width: 190,
      render: (_, record) => (
        <span>
          <b>{record.candidate_name_masked}</b>{' '}
          <span className="masked-phone">{record.candidate_phone_masked}</span>
        </span>
      ),
    },
    {
      title: '站点',
      dataIndex: 'station_name',
      width: 140,
    },
    {
      title: '预约状态',
      dataIndex: 'booking_status',
      width: 110,
      render: (value: string) => <BookingStatusTag status={value} />,
    },
    {
      title: '候选人状态',
      dataIndex: 'candidate_status',
      width: 110,
      render: (value: string) => <StatusTag status={value} />,
    },
    {
      title: '兴趣等级',
      dataIndex: 'interest_level',
      width: 96,
      render: (value: string) => <InterestTag level={value} />,
    },
    {
      title: '操作',
      key: 'action',
      width: 96,
      render: (_, record) => (
        <Button
          type="link"
          size="small"
          onClick={() => navigate(`/candidates/${record.candidate_id}`)}
        >
          查看详情
        </Button>
      ),
    },
  ];

  const weekDays = data?.days ?? [];

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h2 className="page-title">面试日程</h2>
          <p className="page-desc">按日 / 周查看已预约的到面安排（仅显示有效预约，不含已取消）。</p>
        </div>
      </div>

      <Card className="filter-card" size="small">
        <Space wrap size={[12, 12]} align="center">
          <Segmented<ViewMode>
            value={view}
            onChange={(value) => setView(value)}
            options={[
              { label: '日视图', value: 'day' },
              { label: '周视图', value: 'week' },
            ]}
          />
          <DatePicker
            allowClear={false}
            value={date}
            onChange={(value) => {
              if (value) setDate(value);
            }}
            format="YYYY-MM-DD"
          />
          <Button onClick={() => setDate(dayjs())}>今天</Button>
          <Select
            allowClear
            placeholder="全部站点"
            style={{ width: 160 }}
            value={stationId}
            options={stations.map((s) => ({ value: s.id, label: s.name }))}
            onChange={(value) => setStationId(value)}
          />
          <Button icon={<ReloadOutlined />} onClick={fetchSchedule}>
            刷新
          </Button>
          {data && (
            <span className="schedule-range">
              {dayjs(data.from).format('YYYY-MM-DD HH:mm')} ~ {dayjs(data.to).format('YYYY-MM-DD HH:mm')}
            </span>
          )}
        </Space>
      </Card>

      {error && <Alert type="error" showIcon message={error} style={{ marginBottom: 12 }} />}

      <Spin spinning={loading}>
        {view === 'day' ? (
          <Card className="table-card" styles={{ body: { padding: 0 } }}>
            <Table<ScheduleItem>
              rowKey="booking_id"
              columns={columns}
              dataSource={dayItems}
              pagination={false}
              locale={{
                emptyText: (
                  <Empty
                    image={Empty.PRESENTED_IMAGE_SIMPLE}
                    description={`${date.format('YYYY-MM-DD')} 暂无面试安排`}
                  />
                ),
              }}
              scroll={{ x: 900 }}
            />
          </Card>
        ) : (
          <div className="week-grid">
            {weekDays.map((day) => (
              <Card
                key={day.date}
                size="small"
                className={`week-col ${
                  day.date === dayjs().format('YYYY-MM-DD') ? 'is-today' : ''
                }`}
                title={
                  <span className="week-col-title">
                    <span>{dayjs(day.date).format('MM-DD')}</span>
                    <span className="week-col-weekday">{day.weekday}</span>
                  </span>
                }
                extra={<Tag>{day.items.length} 场</Tag>}
              >
                {day.items.length === 0 ? (
                  <div className="week-empty">无预约</div>
                ) : (
                  <div className="week-items">
                    {day.items.map((item) => (
                      <div
                        key={item.booking_id}
                        className="week-item"
                        onClick={() => navigate(`/candidates/${item.candidate_id}`)}
                      >
                        <div className="week-item-time">
                          {dayjs(item.slot_start).format('HH:mm')}–{dayjs(item.slot_end).format('HH:mm')}
                        </div>
                        <div className="week-item-name">{item.candidate_name_masked}</div>
                        <div className="week-item-station">{item.station_name}</div>
                        <BookingStatusTag status={item.booking_status} />
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            ))}
            {weekDays.length === 0 && !loading && (
              <Card size="small" style={{ gridColumn: '1 / -1' }}>
                <Empty description="本周暂无面试安排" />
              </Card>
            )}
          </div>
        )}
      </Spin>
    </div>
  );
}
