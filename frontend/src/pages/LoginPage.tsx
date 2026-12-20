import { useState } from 'react';
import { Alert, Button, Card, Form, Input, Typography } from 'antd';
import { LockOutlined, UserOutlined } from '@ant-design/icons';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';
import { errorMessage } from '../api/client';

interface LoginFormValues {
  username: string;
  password: string;
}

export default function LoginPage() {
  const { employee, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (employee) return <Navigate to="/candidates" replace />;

  const onFinish = async (values: LoginFormValues) => {
    setSubmitting(true);
    setError(null);
    try {
      await login(values.username.trim(), values.password);
      const from = (location.state as { from?: string } | null)?.from;
      navigate(from && from.startsWith('/') ? from : '/candidates', { replace: true });
    } catch (e) {
      setError(errorMessage(e, '登录失败，请检查用户名与密码'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-page">
      <Card className="login-card" bordered={false}>
        <div className="login-head">
          <div className="login-logo">骑</div>
          <Typography.Title level={3} style={{ margin: 0 }}>
            骑手招募工作台
          </Typography.Title>
          <Typography.Text type="secondary">Recruit Workbench · 员工登录</Typography.Text>
        </div>
        {error && (
          <Alert type="error" showIcon message={error} style={{ marginBottom: 16 }} />
        )}
        <Form<LoginFormValues>
          layout="vertical"
          onFinish={onFinish}
          initialValues={{ username: '', password: '' }}
          autoComplete="off"
          requiredMark={false}
        >
          <Form.Item
            name="username"
            label="用户名"
            rules={[{ required: true, message: '请输入用户名' }]}
          >
            <Input
              size="large"
              prefix={<UserOutlined />}
              placeholder="请输入用户名"
              autoComplete="username"
            />
          </Form.Item>
          <Form.Item
            name="password"
            label="密码"
            rules={[{ required: true, message: '请输入密码' }]}
          >
            <Input.Password
              size="large"
              prefix={<LockOutlined />}
              placeholder="请输入密码"
              autoComplete="current-password"
            />
          </Form.Item>
          <Button type="primary" htmlType="submit" size="large" block loading={submitting}>
            登录
          </Button>
        </Form>
        <Alert
          className="login-demo"
          type="info"
          showIcon
          message="演示账号（合成数据）"
          description={
            <div className="login-demo-lines">
              <div>
                <code>zhang.wei</code> / <code>Demo@1806</code>（张伟 · E1001）
              </div>
              <div>
                <code>li.na</code> / <code>Demo@1806</code>（李娜 · E1002）
              </div>
            </div>
          }
        />
      </Card>
      <div className="login-foot">ClawHunt #1806 · Task 3/5 骑手招募工作台 · 仅使用合成数据</div>
    </div>
  );
}
