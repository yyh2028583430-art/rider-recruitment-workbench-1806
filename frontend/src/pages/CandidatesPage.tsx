import { useCallback, useEffect, useState } from 'react';
import { Button, Card, Input, Select, Space, Table, Tag, message, type TableProps } from 'antd';
import {
  ReloadOutlined,
  SearchOutlined,
  UserOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { useNavigate } from 'react-router-dom';
import { api, errorMessage } from '../api/client';
import {
  INTEREST_OPTIONS,
  InterestTag,
  STATUS_OPTIONS,
  ScreeningBadge,
  StatusTag,
} from '../components/StatusTag';
import type { Candidate, Paged, Station } from '../types';

interface QueryState {
  page: number;
  pageSize: number;
  status?: string;
  stationId?: string;
  interest?: string;
  sourceChannel: string;
  keyword: string;
}

const INITIAL_QUERY: QueryState = {
  page: 1,
  pageSize: 10,
  status: undefined,
  stationId: undefined,
  interest: undefined,
  sourceChannel: '',
  keyword: '',
};

export default function CandidatesPage() {
  const navigate = useNavigate();

  const [stations, setStations] = useState<Station[]>([]);
  const [keywordInput, setKeywordInput] = useState('');
  const [sourceInput, setSourceInput] = useState('');
  const [query, setQuery] = useState<QueryState>(INITIAL_QUERY);
  const [data, setData] = useState<Paged<Candidate>>({
    items: [],
    total: 0,
    page: 1,
    page_size: 10,
  });
  const [loading, setLoading] = useState(false);

  // 站点下拉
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

  // 关键词 300ms 防抖
  useEffect(() => {
    const timer = window.setTimeout(() => {
      const next = keywordInput.trim();
      setQuery((prev) => (prev.keyword === next ? prev : { ...prev, keyword: next, page: 1 }));
    }, 300);
    return () => window.clearTimeout(timer);
  }, [keywordInput]);

  const fetchList = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api<Paged<Candidate>>('/candidates', {
        query: {
          page: query.page,
          page_size: query.pageSize,
          status: query.status,
          station_id: query.stationId,
          interest_level: query.interest,
          source_channel: query.sourceChannel.trim(),
          q: query.keyword,
        },
      });
      setData({
        items: res.items ?? [],
        total: res.total ?? 0,
        page: res.page ?? query.page,
        page_size: res.page_size ?? query.pageSize,
      });
    } catch (e) {
      message.error(errorMessage(e, '加载候选人列表失败'));
      setData({ items: [], total: 0, page: 1, page_size: query.pageSize });
    } finally {
      setLoading(false);
    }
  }, [query]);

  useEffect(() => {
    fetchList();
  }, [fetchList]);

  const updateQuery = (patch: Partial<QueryState>) => {
    setQuery((prev) => ({ ...prev, page: 1, ...patch }));
  };

  const resetFilters = () => {
    setKeywordInput('');
    setSourceInput('');
    setQuery({ ...INITIAL_QUERY, pageSize: query.pageSize });
  };

  const columns: TableProps<Candidate>['columns'] = [
    {
      title: '姓名',
      dataIndex: 'name_masked',
      width: 100,
      render: (value: string) => <span className="cand-name">{value}</span>,
    },
    {
      title: '手机号（脱敏）',
      dataIndex: 'phone_masked',
      width: 150,
      render: (value: string) => <span className="masked-phone">{value}</span>,
    },
    {
      title: '来源渠道',
      dataIndex: 'source_channel',
      width: 140,
      render: (value: string) => <Tag bordered={false}>{value || '—'}</Tag>,
    },
    {
      title: '意向站点',
      dataIndex: 'station_name',
      width: 130,
      render: (value: string | null | undefined) => value || <span className="muted">未分配</span>,
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 110,
      render: (value: string) => <StatusTag status={value} />,
    },
    {
      title: '兴趣等级',
      dataIndex: 'interest_level',
      width: 100,
      render: (value: string) => <InterestTag level={value} />,
    },
    {
      title: '资格初筛',
      dataIndex: 'screening_suggestion',
      width: 130,
      render: (value: string) => <ScreeningBadge value={value} />,
    },
    {
      title: '更新时间',
      dataIndex: 'updated_at',
      width: 150,
      render: (value: string) => (
        <span className="muted">{value ? dayjs(value).format('YYYY-MM-DD HH:mm') : '—'}</span>
      ),
    },
    {
      title: '操作',
      key: 'action',
      width: 96,
      render: (_, record) => (
        <Button type="link" size="small" onClick={() => navigate(`/candidates/${record.id}`)}>
          查看详情
        </Button>
      ),
    },
  ];

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h2 className="page-title">我的候选人</h2>
          <p className="page-desc">
            列表手机号默认脱敏展示；查看完整号码需进入详情并填写原因。
          </p>
        </div>
        <Tag color="blue" className="page-count">
          共 {data.total} 位候选人
        </Tag>
      </div>

      <Card className="filter-card" size="small">
        <Space wrap size={[12, 12]} align="end">
          <div className="filter-item">
            <div className="filter-label">状态</div>
            <Select
              allowClear
              placeholder="全部状态"
              style={{ width: 132 }}
              value={query.status}
              options={STATUS_OPTIONS}
              onChange={(value) => updateQuery({ status: value })}
            />
          </div>
          <div className="filter-item">
            <div className="filter-label">意向站点</div>
            <Select
              allowClear
              placeholder="全部站点"
              style={{ width: 150 }}
              value={query.stationId}
              options={stations.map((s) => ({ value: s.id, label: s.name }))}
              onChange={(value) => updateQuery({ stationId: value })}
            />
          </div>
          <div className="filter-item">
            <div className="filter-label">兴趣等级</div>
            <Select
              allowClear
              placeholder="全部"
              style={{ width: 108 }}
              value={query.interest}
              options={INTEREST_OPTIONS}
              onChange={(value) => updateQuery({ interest: value })}
            />
          </div>
          <div className="filter-item">
            <div className="filter-label">来源渠道</div>
            <Input
              allowClear
              placeholder="如 seed-loadtest"
              style={{ width: 168 }}
              prefix={<UserOutlined />}
              value={sourceInput}
              onChange={(e) => setSourceInput(e.target.value)}
              onPressEnter={() => updateQuery({ sourceChannel: sourceInput })}
              onBlur={() => {
                if (sourceInput.trim() !== query.sourceChannel.trim()) {
                  updateQuery({ sourceChannel: sourceInput });
                }
              }}
            />
          </div>
          <div className="filter-item">
            <div className="filter-label">搜索</div>
            <Input
              allowClear
              placeholder="姓名 / 手机号 / 区域 / 渠道"
              style={{ width: 240 }}
              prefix={<SearchOutlined />}
              value={keywordInput}
              onChange={(e) => setKeywordInput(e.target.value)}
              onPressEnter={() => updateQuery({ keyword: keywordInput.trim() })}
            />
          </div>
          <Space>
            <Button type="primary" icon={<SearchOutlined />} onClick={() => updateQuery({ sourceChannel: sourceInput, keyword: keywordInput.trim() })}>
              查询
            </Button>
            <Button icon={<ReloadOutlined />} onClick={resetFilters}>
              重置
            </Button>
          </Space>
        </Space>
      </Card>

      <Card className="table-card" styles={{ body: { padding: 0 } }}>
        <Table<Candidate>
          rowKey="id"
          loading={loading}
          columns={columns}
          dataSource={data.items}
          scroll={{ x: 1120 }}
          onRow={(record) => ({
            onClick: (e) => {
              const target = e.target as HTMLElement;
              if (target.closest('button, a')) return;
              navigate(`/candidates/${record.id}`);
            },
          })}
          rowClassName="clickable-row"
          pagination={{
            current: query.page,
            pageSize: query.pageSize,
            total: data.total,
            showSizeChanger: true,
            pageSizeOptions: [10, 20, 50],
            showTotal: (total) => `共 ${total} 条`,
            onChange: (page, pageSize) => {
              if (pageSize !== query.pageSize) {
                setQuery((prev) => ({ ...prev, page: 1, pageSize }));
              } else {
                setQuery((prev) => ({ ...prev, page }));
              }
            },
          }}
        />
      </Card>
    </div>
  );
}
