import { Watermark } from 'antd';
import dayjs from 'dayjs';
import type { ReactNode } from 'react';
import { useAuth } from '../auth/AuthContext';

/**
 * 个人水印：所有登录后页面平铺「姓名 · 工号 · 日期」（如：张伟 · E1001 · 2026-12-20）。
 * 用 Ant Design <Watermark> 实现，覆盖整个布局，pointer-events: none 不影响操作。
 */
export default function PersonalWatermark({ children }: { children: ReactNode }) {
  const { employee } = useAuth();
  const today = dayjs().format('YYYY-MM-DD');
  const text = `${employee?.name ?? '员工'} · ${employee?.employee_no ?? '----'} · ${today}`;

  return (
    <Watermark
      content={text}
      rotate={-22}
      gap={[100, 100]}
      zIndex={9}
      font={{ color: 'rgba(0, 0, 0, 0.16)', fontSize: 16, fontWeight: 500 }}
      style={{ minHeight: '100vh' }}
    >
      {children}
    </Watermark>
  );
}
