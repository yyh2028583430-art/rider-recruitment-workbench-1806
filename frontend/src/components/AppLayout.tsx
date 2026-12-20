import { Avatar, Button, Layout, Menu, Space, Typography } from 'antd';
import {
  CalendarOutlined,
  EnvironmentOutlined,
  LogoutOutlined,
  TeamOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';
import PersonalWatermark from './PersonalWatermark';

const { Header, Sider, Content } = Layout;

const MENU_ITEMS = [
  { key: '/candidates', icon: <TeamOutlined />, label: '我的候选人' },
  { key: '/schedule', icon: <CalendarOutlined />, label: '面试日程' },
  { key: '/stations', icon: <EnvironmentOutlined />, label: '站点与名额' },
];

export default function AppLayout() {
  const { employee, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const selectedKey =
    MENU_ITEMS.find(
      (item) =>
        location.pathname === item.key || location.pathname.startsWith(`${item.key}/`),
    )?.key ?? '/candidates';
  const currentTitle = MENU_ITEMS.find((item) => item.key === selectedKey)?.label ?? '';

  return (
    <PersonalWatermark>
      <Layout style={{ minHeight: '100vh' }}>
        <Sider theme="light" width={208} className="app-sider">
          <div className="brand">
            <span className="brand-logo">骑</span>
            <div>
              <div className="brand-title">骑手招募工作台</div>
              <div className="brand-sub">Recruit Workbench</div>
            </div>
          </div>
          <Menu
            mode="inline"
            selectedKeys={[selectedKey]}
            items={MENU_ITEMS}
            onClick={(e) => navigate(e.key)}
            style={{ borderInlineEnd: 'none' }}
          />
          <div className="sider-foot">
            <div>1806 · Task 3/5</div>
            <div>合成数据演示环境</div>
          </div>
        </Sider>
        <Layout>
          <Header className="app-header">
            <Typography.Text className="app-header-title">{currentTitle}</Typography.Text>
            <Space size={12}>
              <span className="app-user">
                <Avatar
                  size={28}
                  icon={<UserOutlined />}
                  style={{ backgroundColor: '#1677ff' }}
                />
                <span className="app-user-name">{employee?.name}</span>
                <span className="app-user-no">（{employee?.employee_no}）</span>
              </span>
              <Button
                size="small"
                icon={<LogoutOutlined />}
                onClick={() => {
                  logout();
                  navigate('/login');
                }}
              >
                退出
              </Button>
            </Space>
          </Header>
          <Content className="app-content">
            <Outlet />
          </Content>
        </Layout>
      </Layout>
    </PersonalWatermark>
  );
}
